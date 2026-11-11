# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The one place text leaves the machine: a call to the model provider the user chose.

Sent: the fixed prompt (prompts/methods-extract-v1.md) with the response schema, the
Document text, and the list of RRIDs found in it. Nothing else. Nothing is written to
disk here.

The reply is validated against the schema. If it fails, the model is shown the errors
once and asked again; if it fails again, no result is given (never a partial one).

Credentials: the Anthropic SDK reads ANTHROPIC_API_KEY, or an `ant auth login` sign-in.
With a LocalModel (reader/local.py) the same text goes to a model server you run instead,
and nothing goes to Anthropic.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import jsonschema

from ..ingest.document import Document
from ..verify import find_rrids
from .local import LocalModel, Turn
from .schema import RESPONSE

PROMPT_ID = "methods-extract-v1"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "high"  # Opus 5.5 defaults to medium; reading every step carefully is the job
MAX_ERRORS_SHOWN = 20


def _prompt_path() -> Path:
    here = Path(__file__).resolve()
    src = here.parents[3] / "prompts" / f"{PROMPT_ID}.md"
    return src if src.is_file() else here.parents[1] / "_prompts" / f"{PROMPT_ID}.md"


def load_prompt() -> str:
    text = _prompt_path().read_text(encoding="utf-8")
    if text.startswith("<!--"):  # licence/provenance comment; the model does not need it
        text = text[text.index("-->") + 3:].lstrip()
    return (
        text
        + "\n\n## Response format\n\nReturn ONLY one JSON object, with no text before or after it and "
          "no code fence. It must validate against this JSON Schema:\n\n"
        + json.dumps(RESPONSE, separators=(",", ":"))
        + "\n"
    )


def user_message(doc: Document) -> tuple[str, list[str]]:
    rrids = find_rrids(doc.text)
    msg = (
        "<rrids_found>\n" + ("\n".join(rrids) if rrids else "(none)") + "\n</rrids_found>\n\n"
        "<methods_text>\n" + doc.text + "</methods_text>"
    )
    return msg, rrids


@dataclass
class ModelReply:
    data: dict | None
    model_requested: str
    model_served: str
    stop_reason: str
    usage: dict = field(default_factory=dict)
    fallback_used: bool = False
    attempts: int = 1
    error: str | None = None


def _extract_json(text: str):
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0]
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the reply")
    return json.loads(t[start:end + 1])


def _schema_errors(data) -> list[str]:
    v = jsonschema.Draft202012Validator(RESPONSE)
    errs = sorted(v.iter_errors(data), key=lambda e: list(e.absolute_path))
    return [f"at {'/'.join(map(str, e.absolute_path)) or '(top)'}: {e.message[:200]}" for e in errs]


def _add_usage(total: dict, u) -> None:
    for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
        total[k] = (total.get(k) or 0) + (getattr(u, k, None) or 0)


def _anthropic_sender(client, model: str, effort: str, system_text: str):
    system = [{"type": "text", "text": system_text, "cache_control": {"type": "ephemeral"}}]

    def send(messages: list[dict]) -> Turn:
        with client.beta.messages.stream(
            model=model,
            max_tokens=64000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # a declined request is re-run on Anthropic's recommended model
            system=system,
            messages=messages,
            output_config={"effort": effort},
        ) as stream:
            final = stream.get_final_message()
        usage: dict = {}
        _add_usage(usage, final.usage)
        turn = Turn("".join(b.text for b in final.content if b.type == "text"),
                    final.content,  # passed back unchanged on a retry
                    final.stop_reason, final.model, usage,
                    any(getattr(e, "type", None) == "fallback_message"
                        for e in (getattr(final.usage, "iterations", None) or [])))
        if final.stop_reason == "refusal":
            turn.error = "The model declined this text (and so did the fallback). Nothing was read."
        elif final.stop_reason == "max_tokens":
            turn.error = "The reply was cut off at the output limit; no partial result is given."
        return turn

    return send


def call_model(doc: Document, model: str = DEFAULT_MODEL, effort: str = DEFAULT_EFFORT,
               client=None) -> tuple[ModelReply, list[str]]:
    """client: an Anthropic client (default: one from this computer's credentials), or a
    LocalModel, in which case `model` and `effort` are ignored and the local model is used."""
    msg, rrids = user_message(doc)
    system_text = load_prompt()
    if isinstance(client, LocalModel):
        model = client.model_id
        send = lambda messages: client.send(system_text, messages)  # noqa: E731
    else:
        import anthropic
        send = _anthropic_sender(client or anthropic.Anthropic(), model, effort, system_text)
    messages = [{"role": "user", "content": msg}]
    reply = ModelReply(None, model, model, "", {})

    for attempt in (1, 2):
        reply.attempts = attempt
        turn = send(messages)
        for k, v in turn.usage.items():
            reply.usage[k] = (reply.usage.get(k) or 0) + v
        reply.model_served = turn.model_served
        reply.stop_reason = turn.stop_reason
        reply.fallback_used = reply.fallback_used or turn.fallback_used
        if turn.error:
            reply.error = turn.error
            return reply, rrids
        try:
            data = _extract_json(turn.text)
            errors = _schema_errors(data)
        except ValueError as e:  # includes json.JSONDecodeError
            data, errors = None, [f"not valid JSON: {e}"]
        if not errors:
            reply.data = data
            return reply, rrids
        if attempt == 2:
            reply.error = (f"The model's reply did not match the required format after a retry "
                           f"({len(errors)} problem(s), first: {errors[0]}). No result is given.")
            return reply, rrids
        messages = messages + [
            {"role": "assistant", "content": turn.content},
            {"role": "user", "content": "Your reply does not validate against the schema:\n- "
                + "\n- ".join(errors[:MAX_ERRORS_SHOWN])
                + "\nReturn the corrected, complete JSON object only."},
        ]
    return reply, rrids
