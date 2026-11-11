# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The web app, driven as WSGI with a fake model: no network, no model call."""

import base64
import io
import json
from pathlib import Path

from protocol_gap_checker.web.app import make_app

FIX = Path(__file__).parent / "fixtures" / "xml" / "synthetic_article.xml"


class Recorder:
    def __init__(self):
        self.keys, self.docs = [], []

    def client(self, key):
        self.keys.append(key)
        return object()

    def check(self, doc, client):
        self.docs.append(doc)
        return {"protocols": [], "findings": [], "wording": "possible gaps"}, {}, None


def call(app, method="GET", path="/", body=None, host="localhost:8765", origin=None, ctype="application/json"):
    raw = json.dumps(body).encode() if isinstance(body, (dict, list)) else (body or b"")
    env = {"REQUEST_METHOD": method, "PATH_INFO": path, "HTTP_HOST": host, "CONTENT_TYPE": ctype,
           "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw)}
    if origin:
        env["HTTP_ORIGIN"] = origin
    out = {}

    def start(status, headers):
        out["status"], out["headers"] = status, dict(headers)

    payload = b"".join(app(env, start))
    return int(out["status"][:3]), out["headers"], payload


def xml_body(**extra):
    return {"file": {"name": "a.xml", "data": base64.b64encode(FIX.read_bytes()).decode()}, **extra}


def test_page_and_assets_served_with_strict_headers():
    app = make_app(True, Recorder().client, Recorder().check)
    for path in ("/", "/app.js", "/style.css"):
        code, headers, payload = call(app, path=path)
        assert code == 200 and payload
        assert "script-src 'self'" in headers["Content-Security-Policy"]
        assert headers["Cache-Control"] == "no-store" and headers["Referrer-Policy"] == "no-referrer"
        assert "Set-Cookie" not in headers


def test_page_uses_text_not_html_for_results():
    js = (Path(__file__).parents[1] / "src/protocol_gap_checker/web/static/app.js").read_text()
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js


def test_public_mode_requires_a_key_and_never_uses_server_credentials():
    rec = Recorder()
    app = make_app(False, rec.client, rec.check)
    code, _, payload = call(app, "POST", "/api/check", xml_body(), host="gapcheck.example.org")
    assert code == 400 and b"API key is needed" in payload and rec.keys == []
    code, _, _ = call(app, "POST", "/api/check", xml_body(api_key="sk-test"), host="gapcheck.example.org")
    assert code == 200 and rec.keys == ["sk-test"]


def test_local_mode_uses_own_credentials_when_key_blank():
    rec = Recorder()
    app = make_app(True, rec.client, rec.check)
    code, _, payload = call(app, "POST", "/api/check", xml_body(), origin="http://localhost:8765")
    assert code == 200 and rec.keys == [None]
    assert json.loads(payload)["wording"] == "possible gaps"
    assert "Lysates were separated" in rec.docs[0].text  # read from memory


def test_local_mode_refuses_other_sites_and_rebound_hosts():
    rec = Recorder()
    app = make_app(True, rec.client, rec.check)
    assert call(app, "POST", "/api/check", xml_body(), origin="https://evil.example")[0] == 403
    assert call(app, "POST", "/api/check", xml_body(), host="evil.example:8765")[0] == 403
    # a form post (no JSON content type) is refused, so no cross-site simple request gets through
    assert call(app, "POST", "/api/check", b"x=1", ctype="text/plain")[0] == 415
    assert rec.keys == []


def test_pasted_text_and_errors_are_plain():
    rec = Recorder()
    app = make_app(True, rec.client, rec.check)
    assert call(app, "POST", "/api/check", {"text": "Membranes were blocked in milk."})[0] == 200
    code, _, payload = call(app, "POST", "/api/check", {"text": "  "})
    assert code == 400 and b"Choose a file" in payload
    code, _, payload = call(app, "POST", "/api/check", {"file": {"name": "a.xml", "data": "%%%"}})
    assert code == 400 and b"could not be decoded" in payload


def test_model_error_is_reported_without_a_result():
    app = make_app(True, Recorder().client, lambda d, c: (None, {}, "The model declined this text."))
    code, _, payload = call(app, "POST", "/api/check", xml_body())
    assert code == 502 and json.loads(payload) == {"error": "The model declined this text."}


def test_key_never_appears_in_any_response():
    def boom(doc, client):
        raise RuntimeError("sk-secret-123 leaked?")
    app = make_app(False, Recorder().client, boom)
    code, _, payload = call(app, "POST", "/api/check", xml_body(api_key="sk-secret-123"), host="x.org")
    assert code == 500 and b"sk-secret" not in payload
