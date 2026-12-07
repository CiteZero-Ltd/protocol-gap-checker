# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The web page: a WSGI app that stores nothing.

Each check arrives as one JSON request (the file's bytes, base64, and optionally an API
key). The file is read in memory, never written to disk; the key is used for that one
model call and then dropped. There is no database, no session, no cookie, and the
request log records only method, path and status.

Two modes:
- local (`gapcheck serve`): listens on this computer only. With no key typed, it uses
  this computer's own credentials (ANTHROPIC_API_KEY or an `ant auth login` sign-in).
  Requests must come from the page itself (Host and Origin checked), so another website
  open in the browser cannot spend those credentials.
- public (`gapcheck serve --public`, or create_public_app() under a WSGI server): every
  check must bring its own key; the server's credentials are never used.

With `--local MODEL` (local mode only) every check goes to a model server you run, no key
is asked for, and nothing goes to Anthropic.
"""

from __future__ import annotations

import base64
import binascii
import json
import sys
from importlib import resources

from .. import __version__
from ..reader import DEFAULT_MODEL, PROMPT_ID

MAX_BODY = 30 * 1024 * 1024  # base64 of a 20 MB PDF plus supplements
MAX_SUPPLEMENTS = 10
MAX_SCREEN = 60  # files a folder may bring to the free screen; at most MAX_SUPPLEMENTS are then read
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}

SECURITY_HEADERS = [
    ("Content-Security-Policy",
     "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; "
     "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cache-Control", "no-store"),
]
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}


class _Refuse(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _static(name: str) -> bytes:
    return resources.files(__package__).joinpath("static", name).read_bytes()


def _decode_file(item, what: str) -> tuple[str, bytes]:
    if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("data"), str):
        raise _Refuse("400 Bad Request", f"{what}: expected a file name and its contents.")
    try:
        return item["name"][:200], base64.b64decode(item["data"], validate=True)
    except (binascii.Error, ValueError):
        raise _Refuse("400 Bad Request", f"{what}: the file contents could not be decoded.") from None


def _screen_records(items) -> list[dict]:
    """The page's record of the screen and the user's choices, kept in the result. Plain strings only."""
    if not isinstance(items, list):
        return []
    out = []
    for it in items[:50]:
        if isinstance(it, dict):
            rec = {k: str(it.get(k) or "")[:300] for k in ("file", "verdict", "decision", "reason")}
            if rec["verdict"] in ("read", "skip", "unsure") and rec["decision"] in ("read", "skip"):
                out.append(rec)
    return out


def _host_name(environ) -> str:
    host = environ.get("HTTP_HOST", "")
    return host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"


def make_app(allow_local_credentials: bool, client_factory=None, checker=None, local=None):
    """client_factory(api_key or None) -> Anthropic client; checker(doc, client) -> (result, meta, error).
    Both exist so tests can run the app without a model call. local: a LocalModel used for
    every check instead (local mode only)."""
    if local is not None and not allow_local_credentials:
        raise ValueError("A local model can be used only by the local (non-public) page.")

    def default_client(api_key):
        import anthropic
        return anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    def default_checker(doc, client):
        from ..cli import check_document
        return check_document(doc, DEFAULT_MODEL, "high", client=client)

    client_factory = client_factory or default_client
    if local is not None:
        client_factory = lambda api_key: local  # noqa: E731  the key field is hidden and ignored
    checker = checker or default_checker

    def info() -> dict:
        from ..rules.evaluator import load_rule
        return {"version": __version__, "model": local.model_id if local else DEFAULT_MODEL, "prompt_id": PROMPT_ID,
                "rule_id": load_rule().rule_id, "local_credentials": allow_local_credentials,
                "local_model": {"host": local.host, "on_this_computer": local.on_this_computer} if local else None}

    def read_body(environ) -> dict:
        if allow_local_credentials:
            # DNS-rebinding and cross-site guard for the mode that can use this computer's credentials
            if _host_name(environ) not in LOCAL_HOSTS:
                raise _Refuse("403 Forbidden", "This local server answers only to localhost.")
            origin = environ.get("HTTP_ORIGIN")
            if origin and origin.split("//", 1)[-1] != environ.get("HTTP_HOST"):
                raise _Refuse("403 Forbidden", "Requests must come from this page.")
        if not environ.get("CONTENT_TYPE", "").startswith("application/json"):
            raise _Refuse("415 Unsupported Media Type", "Send JSON.")
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            raise _Refuse("400 Bad Request", "Empty request.")
        if length > MAX_BODY:
            raise _Refuse("413 Payload Too Large", "The files are too large (limit about 20 MB in all).")
        try:
            body = json.loads(environ["wsgi.input"].read(length))
        except (ValueError, UnicodeDecodeError):
            raise _Refuse("400 Bad Request", "The request was not valid JSON.") from None
        if not isinstance(body, dict):
            raise _Refuse("400 Bad Request", "The request was not valid JSON.")
        return body

    def supplements_of(body, limit=MAX_SUPPLEMENTS) -> list[tuple[str, bytes]]:
        supps = body.get("supplements") or []
        if not isinstance(supps, list) or len(supps) > limit:
            raise _Refuse("400 Bad Request", f"At most {limit} supplementary files"
                          + (" can be read in one check: skip the least relevant." if limit == MAX_SUPPLEMENTS else "."))
        return [_decode_file(s, "Supplementary file") for s in supps]

    def screen(environ) -> dict:
        """Free: no key, no model call. Reads each supplementary file's text here and says
        whether it looks worth sending to the model."""
        from ..ingest.screen import screen_file
        return {"screens": [screen_file(n, d).as_dict() for n, d in supplements_of(read_body(environ), MAX_SCREEN)]}

    def check(environ) -> dict:
        body = read_body(environ)

        api_key = None if local is not None else (body.get("api_key") or None)
        if api_key is not None and (not isinstance(api_key, str) or len(api_key) > 500):
            raise _Refuse("400 Bad Request", "The API key is not in a recognisable form.")
        if not api_key and not allow_local_credentials:
            raise _Refuse("400 Bad Request", "An API key is needed: this server does not use its own.")

        from ..ingest import load_bytes
        supplements = supplements_of(body)
        screens = _screen_records(body.get("screen"))
        try:
            if body.get("file"):
                name, data = _decode_file(body["file"], "Article file")
                doc = load_bytes(name, data, supplements)
            elif isinstance(body.get("text"), str) and body["text"].strip():
                doc = load_bytes("pasted.txt", body["text"].encode("utf-8"), supplements)
            else:
                raise _Refuse("400 Bad Request", "Choose a file or paste the Methods text.")
        except _Refuse:
            raise
        except ImportError as e:
            raise _Refuse("400 Bad Request", str(e)) from None
        except ValueError as e:  # size refusal, encoding, unknown backend: messages carry no text
            raise _Refuse("400 Bad Request", str(e)[:300]) from None
        except Exception as e:  # a malformed PDF or XML
            raise _Refuse("400 Bad Request", f"The file could not be read ({type(e).__name__}).") from None
        if not doc.text.strip():
            raise _Refuse("422 Unprocessable Entity", "No text could be taken from this file. " + " ".join(doc.notes))

        try:
            client = client_factory(api_key)
            del api_key, body
            result, meta, error = checker(doc, client)
        except _Refuse:
            raise
        except Exception as e:
            raise _Refuse(*_api_error(e)) from None
        if error:
            raise _Refuse("502 Bad Gateway", error)
        if screens:
            result["supplements_screen"] = screens
        return result

    def app(environ, start_response):
        path, method = environ.get("PATH_INFO", "/"), environ.get("REQUEST_METHOD", "GET")
        try:
            if method == "GET" and path in STATIC:
                name, ctype = STATIC[path]
                payload, status, headers = _static(name), "200 OK", [("Content-Type", ctype)]
            elif method == "GET" and path == "/api/info":
                payload, status = json.dumps(info()).encode(), "200 OK"
                headers = [("Content-Type", "application/json")]
            elif method == "POST" and path == "/api/screen":
                payload = json.dumps(screen(environ), ensure_ascii=False).encode("utf-8")
                status, headers = "200 OK", [("Content-Type", "application/json; charset=utf-8")]
            elif method == "POST" and path == "/api/check":
                payload = json.dumps(check(environ), ensure_ascii=False).encode("utf-8")
                status, headers = "200 OK", [("Content-Type", "application/json; charset=utf-8")]
            else:
                raise _Refuse("404 Not Found", "Not found.")
        except _Refuse as r:
            payload, status = json.dumps({"error": r.message}).encode(), r.status
            headers = [("Content-Type", "application/json")]
        start_response(status, headers + SECURITY_HEADERS + [("Content-Length", str(len(payload)))])
        return [payload]

    return app


def _api_error(e: Exception) -> tuple[str, str]:
    """Plain words for provider errors. Never echoes the key or the request."""
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        anthropic = None
    if anthropic is not None:
        if isinstance(e, anthropic.AuthenticationError):
            return "401 Unauthorized", "The API key was refused by the model provider."
        if isinstance(e, anthropic.PermissionDeniedError):
            return "403 Forbidden", "This API key may not use the model (check its workspace and model access)."
        if isinstance(e, anthropic.RateLimitError):
            return "429 Too Many Requests", "The model provider's rate or spend limit was reached. Try again later."
        if isinstance(e, anthropic.APIStatusError):
            return "502 Bad Gateway", f"The model provider returned an error (HTTP {e.status_code})."
        if isinstance(e, anthropic.APIConnectionError):
            return "502 Bad Gateway", "Could not reach the model provider."
    if type(e).__name__ in ("AnthropicError",) or "credential" in str(e).lower() or "api_key" in str(e).lower():
        return "401 Unauthorized", "No credentials: type an API key, or sign in on this computer with `ant auth login`."
    print(f"gapcheck serve: check failed ({type(e).__name__})", file=sys.stderr)
    return "500 Internal Server Error", "Something went wrong during the check."


def create_public_app():
    """For hosting under a WSGI server, e.g. gunicorn 'protocol_gap_checker.web.app:create_public_app()'."""
    return make_app(allow_local_credentials=False)


def serve(host: str = "127.0.0.1", port: int = 8765, public: bool = False, local=None) -> None:
    import socketserver
    from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

    if not public and host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("gapcheck serve: without --public the server may use this computer's credentials, "
                         "so it listens on 127.0.0.1 only. Add --public (every check then needs its own key).")
    if public and local is not None:
        raise SystemExit("gapcheck serve: --local works with the page on this computer only, not with --public.")

    class Server(socketserver.ThreadingMixIn, WSGIServer):
        daemon_threads = True

    class QuietHandler(WSGIRequestHandler):
        def log_message(self, fmt, *args):  # method, path, status only; never bodies or headers
            req = self.requestline.split(" ")
            sys.stderr.write(f"{req[0] if req else '?'} {req[1] if len(req) > 1 else '?'} {args[1] if len(args) > 1 else ''}\n")

    app = make_app(allow_local_credentials=not public, local=local)
    with make_server(host, port, app, server_class=Server, handler_class=QuietHandler) as httpd:
        mode = ("public: every check needs its own API key" if public else
                f"local model {local.model_id} at {local.host}" if local else
                "local: a blank key uses this computer's sign-in")
        print(f"gapcheck web page on http://{'localhost' if host == '127.0.0.1' else host}:{port}/  ({mode}). "
              "Nothing is stored. Ctrl+C to stop.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
