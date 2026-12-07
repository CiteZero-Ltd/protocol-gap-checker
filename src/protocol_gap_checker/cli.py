# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""gapcheck: possible gaps in the antibody-staining conditions of a Methods text.

    gapcheck check article.xml [--supplement supp_methods.txt ...] [--json result.json]
    gapcheck check article.xml --local qwen3:32b   (a model on this computer; nothing goes to Anthropic)
    gapcheck serve [--public] [--local MODEL]      (the web page, on http://localhost:8765/)
    gapcheck eval run|score|claims ...   (accuracy against the human coding)

Nothing is written to disk unless --json or --save-reply is given.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
import textwrap

from .assemble import assemble
from .ingest import load
from .reader import DEFAULT_MODEL, PROMPT_ID, LocalModel, LocalModelError, call_model

STEP_LABEL = {
    "fixation": "Fixation", "retrieval": "Antigen retrieval", "permeabilization": "Permeabilisation",
    "blocking": "Blocking", "primary_incubation": "Primary incubation",
    "secondary_incubation": "Secondary incubation", "washes": "Washes", "detection": "Detection",
    "section_thickness": "Section thickness",
}
OUTCOME = {0: "not found", 1: "named only", 2: "specified", "X": "stated not done"}


def _wrap(s: str, indent: str = "      ") -> str:
    return textwrap.fill(s, width=100, initial_indent=indent, subsequent_indent=indent)


def render(result: dict, reply_meta: dict) -> str:
    out = []
    out.append(f"Possible gaps in antibody-staining Methods  (rule {result['rule_id']}, "
               f"model {reply_meta['model_served']}, prompt {PROMPT_ID})")
    out.append("No item type has measured accuracy yet: every finding is a POSSIBLE gap, to check.\n")
    for p in result["protocols"]:
        label = f" ({p['label']})" if p["label"] else ""
        inh = f", follows {p['inherits_from']}" if p.get("inherits_from") and p.get("inherits_evidence") else ""
        out.append(f"{p['protocol_id']}  {p['technique']}{label}{inh}   sample: {p['prep_type']['value'] or 'not stated'}")
        out.append(_wrap(f"anchor: \"{p['anchor']['quote']}\""))
        if p.get("outsourced"):
            o = p["outsourced"]
            out.append(_wrap(f"run by: {', '.join(o['kinds'])} ({o.get('provider') or 'not named'}). "
                             "Conditions may live in the provider's or instrument's protocol rather than "
                             "in the paper; they still count as not stated here."))
            out.append(_wrap(f"outsourced: \"{o['evidence']['quote']}\""))
        for s, lab in STEP_LABEL.items():
            st = p["steps"][s]
            if not st.get("applicable"):
                continue
            mark = {"pass": "ok ", "possible_gap": "GAP"}[st["rule_result"]]
            prov = f" [{st['provenance']}]" if st["provenance"] == "inherited" else ""
            ess = " *" if st.get("essential") else ""
            out.append(f"   {mark} {lab:<22}{OUTCOME[st['outcome']]}{prov}{ess}")
        out.append("")
    if result["findings"]:
        out.append("Findings (each with the sentence(s) it rests on)")
        for f in result["findings"]:
            out.append(f"  {f['id']} {f['protocol_id']}: {f['message']}")
            for e in f["evidence"]:
                q = e.get("quote") or e.get("table_row")
                out.append(_wrap(f"{e['role']}: \"{q}\""))
            if f.get("question"):
                out.append(_wrap(f"ask: {f['question']}"))
        out.append("")
    for i in result["also_worth_stating"]:
        out.append(f"  info {i['protocol_id']}: {i['message']}")
    if result["dropped"]:
        out.append(f"\n{len(result['dropped'])} item(s) dropped because their quotation or identifier "
                   "was not found in the text (see --json for the list).")
    for n in result["notes"]:
        out.append(_wrap(f"note: {n}", "  "))
    skipped = [r for r in result.get("supplements_screen", []) if r["decision"] == "skip"]
    if skipped:
        out.append("\nSupplementary files not read (free screen; steps described only there show as possible gaps):")
        for r in skipped:
            out.append(_wrap(f"{r['file']}: {r['reason']}", "  "))
    out.append("\n* essential step under the rule. The essential-step list is an analytic choice, not a standard.")
    return "\n".join(out)


def check_document(doc, model: str = DEFAULT_MODEL, effort: str = "high", client=None,
                   save_reply: str | None = None) -> tuple[dict | None, dict, str | None]:
    """Read one Document and return (result, model metadata, error). One model call (two if
    the first reply fails validation). Nothing is written unless save_reply is given."""
    try:
        reply, rrids = call_model(doc, model=model, effort=effort, client=client)
    except LocalModelError as e:
        return None, {"model_requested": client.model_id}, str(e)
    meta = {"model_requested": reply.model_requested, "model_served": reply.model_served,
            "fallback_used": reply.fallback_used, "stop_reason": reply.stop_reason,
            "attempts": reply.attempts, "usage": reply.usage}
    if save_reply:
        with open(save_reply, "w", encoding="utf-8") as fh:
            json.dump({"meta": meta, "data": reply.data}, fh, indent=1, ensure_ascii=False)
    if reply.error:
        return None, meta, reply.error
    result = assemble(reply.data, doc, rrids, f"{reply.model_served}|{PROMPT_ID}")
    result["model"] = meta
    result["prompt_id"] = PROMPT_ID
    return result, meta, None


def check_file(path, supplements=(), model: str = DEFAULT_MODEL, effort: str = "high",
               save_reply: str | None = None, client=None) -> tuple[dict | None, dict, str | None]:
    return check_document(load(path, list(supplements)), model, effort, client=client, save_reply=save_reply)


def expand_supplements(items) -> list[str]:
    """Files as given; a folder becomes every file in it and its subfolders (hidden files left out)."""
    out = []
    for it in items:
        p = Path(it)
        if p.is_dir():
            out += sorted(str(f) for f in p.rglob("*")
                          if f.is_file() and not any(part.startswith(".") for part in f.relative_to(p).parts))
        else:
            out.append(str(p))
    return out


def screen_supplements(paths, unsure: str = "ask", ask=input, out=sys.stderr):
    """Free screen of each supplementary file. Returns (files to read, screen records).
    'unsure' files are put to the user when there is a terminal; otherwise `unsure` decides
    ('ask' then means read: missing a methods file costs accuracy, reading one costs a little)."""
    from .ingest.screen import screen_file
    keep, records = [], []
    interactive = unsure == "ask" and sys.stdin.isatty()
    for p in paths:
        s = screen_file(Path(p).name, Path(p).read_bytes())
        decision = s.verdict
        if s.verdict == "unsure":
            if interactive:
                print(f"\nNot sure whether {s.name} describes antibody staining ({s.reason}).", file=out)
                if s.example:
                    print(f'  e.g. "{s.example}"', file=out)
                ans = ask(f"Read {s.name}? It adds about {s.chars // 4:,} tokens to the cost. [y/N] ")
                decision = "read" if ans.strip().lower().startswith("y") else "skip"
            else:
                decision = "skip" if unsure == "skip" else "read"
        if decision == "read":
            keep.append(p)
        else:
            print(f"Skipped {s.name}: {s.reason}.", file=out)
        rec = s.as_dict()
        rec["decision"] = decision
        records.append(rec)
    return keep, records


def add_local_args(p) -> None:
    p.add_argument("--local", metavar="MODEL",
                   help="use a model on a server you run (Ollama, llama-server, LM Studio, vLLM) instead of "
                        "Anthropic, e.g. qwen3:32b")
    p.add_argument("--local-url", metavar="URL", default=None,
                   help="its OpenAI-compatible address (default $GAPCHECK_LOCAL_URL or http://localhost:11434/v1)")


def local_model(args) -> LocalModel | None:
    """The LocalModel the flags ask for, or None. Says so when text would leave this computer."""
    if not args.local:
        if args.local_url:
            raise SystemExit("gapcheck: --local-url needs --local MODEL.")
        return None
    try:
        lm = LocalModel(args.local, args.local_url)
    except ValueError as e:
        raise SystemExit(f"gapcheck: {e}") from None
    if not lm.on_this_computer:
        print(f"gapcheck: note: {lm.base_url} is not on this computer; the Methods text will be sent to "
              f"{lm.host}.", file=sys.stderr)
    return lm


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gapcheck", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check one article file")
    c.add_argument("file", help="PMC XML (.xml/.nxml), PDF, or plain text")
    c.add_argument("--supplement", action="append", default=[], help="supplementary file, or a folder of them (repeatable)")
    c.add_argument("--screen", default="on", choices=["on", "off"],
                   help="free screen of supplementary files before any model call (default on)")
    c.add_argument("--unsure", default="ask", choices=["ask", "read", "skip"],
                   help="what to do with a file the screen is unsure about (default: ask; read when not interactive)")
    c.add_argument("--model", default=DEFAULT_MODEL)
    c.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    c.add_argument("--json", metavar="PATH", help="also write the full result as JSON to PATH")
    c.add_argument("--save-reply", metavar="PATH", help="write the raw model reply to PATH (debugging)")
    add_local_args(c)
    sv = sub.add_parser("serve", help="run the web page (on this computer unless --public)")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--public", action="store_true",
                    help="for hosting: every check must bring its own API key; this computer's credentials are never used")
    add_local_args(sv)
    from .evaluation.cli import add_parser as add_eval, main as eval_main
    add_eval(sub)
    args = ap.parse_args(argv)
    if args.cmd == "eval":
        return eval_main(args)
    if args.cmd == "serve":
        from .web.app import serve
        serve(args.host, args.port, args.public, local_model(args))
        return 0

    supplements, screens = expand_supplements(args.supplement), []
    if args.screen == "on" and supplements:
        supplements, screens = screen_supplements(supplements, args.unsure)
    elif supplements:  # no screen: still leave out what the checker cannot read
        from .ingest.screen import READABLE
        for p in [p for p in supplements if Path(p).suffix.lower() not in READABLE]:
            print(f"Skipped {Path(p).name}: the checker cannot read this file type.", file=sys.stderr)
        supplements = [p for p in supplements if Path(p).suffix.lower() in READABLE]
    result, meta, error = check_file(args.file, supplements, args.model, args.effort, args.save_reply,
                                     client=local_model(args))
    if result is not None and screens:
        result["supplements_screen"] = screens
    if error:
        print(f"gapcheck: {error}", file=sys.stderr)
        return 2
    print(render(result, meta))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
