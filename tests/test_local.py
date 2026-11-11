# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The local-model backend, against a fake OpenAI-compatible server: no network."""

import io
import json
import urllib.error
from pathlib import Path

import pytest

from protocol_gap_checker.cli import check_document
from protocol_gap_checker.ingest import load
from protocol_gap_checker.reader import LocalModel
from protocol_gap_checker.reader.local import is_loopback
from protocol_gap_checker.web.app import make_app

from .test_web import call, xml_body

FIX = Path(__file__).parent / "fixtures" / "xml" / "synthetic_article.xml"
EMPTY = {"applications": [], "antibodies": [], "notes": [], "supplementary_referenced": False,
         "protocol_citation": {"stated": False, "kind": "", "reference": "", "doi": "", "source_sentence": ""}}


class FakeServer:
    """Answers each POST with the next canned reply; records what was sent."""

    def __init__(self, *contents, finish="stop", prompt_tokens=None):
        self.contents, self.finish, self.prompt_tokens, self.sent = list(contents), finish, prompt_tokens, []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data)
        self.sent.append((req.full_url, dict(req.header_items()), body))
        chars = sum(len(m["content"]) for m in body["messages"])
        reply = {"model": body["model"], "choices": [{"message": {"content": self.contents.pop(0)},
                                                      "finish_reason": self.finish}],
                 "usage": {"prompt_tokens": self.prompt_tokens or chars // 3, "completion_tokens": 100}}
        return io.BytesIO(json.dumps(reply).encode())


def doc():
    return load(FIX)


def test_valid_reply_gives_a_result_and_names_the_local_model():
    srv = FakeServer("<think>{draft}</think>" + json.dumps(EMPTY))
    result, meta, error = check_document(doc(), client=LocalModel("qwen3:32b", opener=srv))
    assert error is None and result["protocols"] == []
    assert meta["model_served"] == "local:qwen3:32b" and result["model"]["model_served"].startswith("local:")
    url, headers, body = srv.sent[0]
    assert url == "http://localhost:11434/v1/chat/completions" and "Authorization" not in headers
    assert body["messages"][0]["role"] == "system" and "Lysates were separated" in body["messages"][1]["content"]


def test_invalid_reply_is_retried_once_then_refused():
    srv = FakeServer("not json", "still not json")
    result, meta, error = check_document(doc(), client=LocalModel("m", opener=srv))
    assert result is None and "after a retry" in error and meta["attempts"] == 2
    retry = srv.sent[1][2]["messages"]
    assert retry[2] == {"role": "assistant", "content": "not json"} and "does not validate" in retry[3]["content"]


def test_input_cut_by_a_small_context_window_is_refused():
    srv = FakeServer(json.dumps(EMPTY), prompt_tokens=2048)
    result, _, error = check_document(doc(), client=LocalModel("m", opener=srv))
    assert result is None and "context window cut the text" in error


def test_reply_cut_at_output_limit_is_refused():
    srv = FakeServer(json.dumps(EMPTY)[:50], finish="length")
    result, _, error = check_document(doc(), client=LocalModel("m", opener=srv))
    assert result is None and "cut off" in error


def test_unreachable_server_is_a_plain_error():
    def down(req, timeout=None):
        raise urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
    result, meta, error = check_document(doc(), client=LocalModel("m", opener=down))
    assert result is None and "Is it running?" in error and meta["model_requested"] == "local:m"


def test_url_key_and_loopback():
    srv = FakeServer(json.dumps(EMPTY))
    lm = LocalModel("m", "http://127.0.0.1:8080/v1/", api_key="local-secret", opener=srv)
    check_document(doc(), client=lm)
    assert srv.sent[0][0] == "http://127.0.0.1:8080/v1/chat/completions"
    assert srv.sent[0][1]["Authorization"] == "Bearer local-secret"
    assert lm.on_this_computer and is_loopback("http://[::1]:1/v1") and not is_loopback("http://gpu.lab.org/v1")
    with pytest.raises(ValueError):
        LocalModel("m", "file:///etc/passwd")


def test_web_page_with_local_model_needs_no_key_and_never_uses_anthropic():
    srv = FakeServer(json.dumps(EMPTY))
    lm = LocalModel("qwen3:32b", opener=srv)
    app = make_app(True, local=lm)
    info = json.loads(call(app, path="/api/info")[2])
    assert info["model"] == "local:qwen3:32b" and info["local_model"]["on_this_computer"] is True
    code, _, payload = call(app, "POST", "/api/check", xml_body(api_key="sk-ignored"))
    assert code == 200 and json.loads(payload)["model"]["model_served"] == "local:qwen3:32b"
    assert len(srv.sent) == 1 and "sk-ignored" not in json.dumps(srv.sent)
    with pytest.raises(ValueError):
        make_app(False, local=lm)
