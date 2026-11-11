# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The one place text leaves the machine: a call to the model provider the user chose.

Sent: the fixed prompt (prompts/methods-extract-v1.md) with the response schema, the
Document text, and the list of RRIDs found in it. Nothing else. Nothing is written to
disk here.

The reply is validated against the schema. If it fails, the model is shown the errors
once and asked again; if it fails again, no result is given (never a partial one).

Credentials: the Anthropic SDK reads ANTHROPIC_API_KEY, or an `ant auth login` sign-in.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import jsonschema

from ..ingest.document import Document
from ..verify import find_rrids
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


def call_model(doc: Document, model: str = DEFAULT_MODEL, effort: str = DEFAULT_EFFORT,
               client=None) -> tuple[ModelReply, list[str]]:
    import anthropic

    client = client or anthropic.Anthropic()
    msg, rrids = user_message(doc)
    system = [{"type": "text", "text": load_prompt(), "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": msg}]
    reply = ModelReply(None, model, model, "", {})

    for attempt in (1, 2):
        reply.attempts = attempt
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
        _add_usage(reply.usage, final.usage)
        reply.model_served = final.model
        reply.stop_reason = final.stop_reason
        reply.fallback_used = reply.fallback_used or any(
            getattr(e, "type", None) == "fallback_message" for e in (getattr(final.usage, "iterations", None) or []))

        if final.stop_reason == "refusal":
            reply.error = "The model declined this text (and so did the fallback). Nothing was read."
            return reply, rrids
        if final.stop_reason == "max_tokens":
            reply.error = "The reply was cut off at the output limit; no partial result is given."
            return reply, rrids
        text = "".join(b.text for b in final.content if b.type == "text")
        try:
            data = _extract_json(text)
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
            {"role": "assistant", "content": final.content},  # passed back unchanged
            {"role": "user", "content": "Your reply does not validate against the schema:\n- "
                + "\n- ".join(errors[:MAX_ERRORS_SHOWN])
                + "\nReturn the corrected, complete JSON object only."},
        ]
    return reply, rrids
