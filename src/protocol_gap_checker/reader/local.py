# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A model running on your own computer, reached through an OpenAI-compatible chat endpoint.

Ollama, llama.cpp's llama-server, LM Studio and vLLM all offer one. The default address is
Ollama's (http://localhost:11434/v1); set another with --local-url or GAPCHECK_LOCAL_URL.
If the server wants a key (vLLM --api-key), put it in GAPCHECK_LOCAL_KEY.

Sent to that server, and nowhere else: the same fixed prompt, Document text and RRID list
as the hosted model gets. Standard library only; no extra package.

Two failure modes of local servers are refused rather than passed on as a result:
- the server cut the input to fit its context window (Ollama does this silently): detected
  when it reports far fewer input tokens than the text holds;
- the reply stopped at the output limit.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from .schema import RESPONSE

DEFAULT_LOCAL_URL = "http://localhost:11434/v1"
CHARS_PER_TOKEN = 4  # rough; only used to notice an input cut to a fraction of its size
CUT_INPUT_RATIO = 0.5
_THINK = re.compile(r"<think>.*?</think>", re.S)


class LocalModelError(Exception):
    """A plain-words problem with the local model server (never contains the document text)."""


def is_loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass
class Turn:
    """One model reply, in the shape the shared reading loop needs."""
    text: str
    content: object          # what to pass back as the assistant message on a retry
    stop_reason: str
    model_served: str
    usage: dict
    fallback_used: bool = False
    error: str | None = None


class LocalModel:
    def __init__(self, model: str, base_url: str | None = None, timeout: float = 3600,
                 api_key: str | None = None, opener=None):
        if not model:
            raise ValueError("Name the local model, e.g. --local qwen3:32b.")
        self.model = model
        self.base_url = (base_url or os.environ.get("GAPCHECK_LOCAL_URL") or DEFAULT_LOCAL_URL).rstrip("/")
        if urlparse(self.base_url).scheme not in ("http", "https"):
            raise ValueError(f"--local-url must start with http:// or https:// (got {self.base_url!r}).")
        self.timeout = timeout
        self.api_key = api_key if api_key is not None else os.environ.get("GAPCHECK_LOCAL_KEY")
        self._open = opener or urllib.request.urlopen

    @property
    def model_id(self) -> str:
        return f"local:{self.model}"

    @property
    def host(self) -> str:
        return urlparse(self.base_url).netloc

    @property
    def on_this_computer(self) -> bool:
        return is_loopback(self.base_url)

    def _post(self, payload: dict) -> dict:
        req = urllib.request.Request(
            self.base_url + "/chat/completions", data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})})
        try:
            with self._open(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                body = json.loads(e.read().decode("utf-8", "replace"))
                err = body.get("error")
                detail = (err.get("message") if isinstance(err, dict) else err) or ""
            except Exception:
                pass
            raise LocalModelError(f"The local model server at {self.host} answered HTTP {e.code}"
                                  + (f": {str(detail)[:200]}" if detail else ".")) from None
        except urllib.error.URLError as e:
            raise LocalModelError(f"Could not reach a local model server at {self.base_url} "
                                  f"({getattr(e, 'reason', e)}). Is it running?") from None
        except TimeoutError:
            raise LocalModelError(f"The local model server at {self.host} did not answer within "
                                  f"{self.timeout:.0f} s.") from None
        except ValueError:
            raise LocalModelError(f"The local model server at {self.host} did not return JSON.") from None

    def send(self, system: str, messages: list[dict]) -> Turn:
        payload = {"model": self.model, "stream": False, "temperature": 0,
                   "messages": [{"role": "system", "content": system}, *messages],
                   # Ask the server to hold the reply to the schema while it writes (Ollama, llama-server
                   # and vLLM support this); small local models otherwise break the format.
                   "response_format": {"type": "json_schema",
                                       "json_schema": {"name": "g-cap_reply", "schema": RESPONSE}}}
        try:
            data = self._post(payload)
        except LocalModelError as e:
            if "HTTP 400" not in str(e):
                raise
            payload.pop("response_format")  # a server without schema support: plain request
            data = self._post(payload)
        try:
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
            finish = choice.get("finish_reason") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise LocalModelError(f"The local model server at {self.host} sent a reply in an unexpected form.") from None
        u = data.get("usage") or {}
        usage = {"input_tokens": u.get("prompt_tokens") or 0, "output_tokens": u.get("completion_tokens") or 0}
        served = f"local:{data.get('model') or self.model}"
        turn = Turn(_THINK.sub("", text), text, finish, served, usage)

        sent_chars = len(system) + sum(len(m["content"]) for m in messages if isinstance(m["content"], str))
        if usage["input_tokens"] and usage["input_tokens"] < CUT_INPUT_RATIO * sent_chars / CHARS_PER_TOKEN:
            turn.error = (f"The local model server read only {usage['input_tokens']} tokens of an input of about "
                          f"{sent_chars // CHARS_PER_TOKEN}: its context window cut the text. Raise it (Ollama: "
                          "OLLAMA_CONTEXT_LENGTH=65536; llama-server: -c 65536) and try again. No result is given.")
        elif finish == "length":
            turn.error = "The reply was cut off at the local model's output limit; no partial result is given."
        return turn
