# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""gapcheck eval run | score | claims"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

from ..rules.evaluator import _config_dir


def add_parser(sub) -> None:
    e = sub.add_parser("eval", help="measure accuracy against the human coding")
    es = e.add_subparsers(dest="eval_cmd", required=True)

    r = es.add_parser("run", help="run the engine on the coded papers (calls the model; costs money)")
    r.add_argument("--truth", action="append", required=True, help="the coding form's CSV export, a folder of exports, or a coding workbook (repeatable)")
    r.add_argument("--papers", required=True, help="folder with <PaperID>.xml/.nxml/.pdf/.txt and <PaperID>_supp* files")
    r.add_argument("--out", required=True, help="folder for result files (outside this repository)")
    r.add_argument("--runs", type=int, default=1, help="runs per paper; 2 or more measures run-to-run agreement")
    r.add_argument("--only", action="append", default=[], help="limit to these Paper IDs (repeatable)")
    r.add_argument("--model", default=None)
    r.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    r.add_argument("--yes", action="store_true", help="go ahead without the cost prompt")
    from ..cli import add_local_args
    add_local_args(r)

    s = es.add_parser("score", help="compare saved results with the human coding (no model calls)")
    s.add_argument("--truth", action="append", required=True,
                   help="the coding form's CSV export, a folder of exports, or a coding workbook (repeatable)")
    s.add_argument("--results", required=True)
    s.add_argument("--report", required=True, help="Markdown report path; the JSON report is written beside it")

    c = es.add_parser("claims", help="write item types that meet the bar into claims.yaml, after sign-off")
    c.add_argument("--report", required=True, help="the JSON report from `gapcheck eval score`")
    c.add_argument("--approved-by", action="append", default=[], required=True,
                   help="name of a person signing off (give it twice: two people sign off)")
    c.add_argument("--item", action="append", default=None, help="claim only these item types, e.g. WB.blocking")
    c.add_argument("--claims", default=None, help="claims.yaml to update (default: the package's config)")


def _bar() -> dict:
    return yaml.safe_load((_config_dir() / "claims.yaml").read_text(encoding="utf-8"))["bar"]


def main(args) -> int:
    from .truth import load_truth

    if args.eval_cmd == "run":
        from ..cli import check_file, local_model
        from ..reader import DEFAULT_MODEL
        from .run import COST_PER_RUN, execute, inside_repository, plan

        out = Path(args.out)
        if inside_repository(out):
            print("gapcheck: results quote the papers; choose an --out folder outside this repository.",
                  file=sys.stderr)
            return 2
        truth = load_truth(args.truth)
        ids = sorted({c.paper for c in truth.codings})
        if args.only:
            ids = [i for i in ids if i in set(args.only)]
        todo, missing = plan(Path(args.papers), out, ids, args.runs)
        if missing:
            print(f"No file found for {len(missing)} coded paper(s): {', '.join(missing)}")
        lm = local_model(args)
        lo, hi = COST_PER_RUN
        if lm:
            print(f"{len(todo)} model call(s) to make on {lm.model_id} at {lm.host} "
                  "(results already saved are skipped).")
        else:
            print(f"{len(todo)} model call(s) to make, about ${lo * len(todo):.0f}–${hi * len(todo):.0f} "
                  f"at Opus 5.5 / effort high (results already saved are skipped).")
        if not todo:
            return 0
        if not args.yes and not lm:
            if not sys.stdin.isatty() or input("Go ahead? [y/N] ").strip().lower() != "y":
                print("Stopped. Nothing was sent.")
                return 1
        if lm:
            def check_file(main, supps, model, effort, _f=check_file):
                return _f(main, supps, model, effort, client=lm)
        failed = execute(todo, out, args.model or DEFAULT_MODEL, args.effort, check_file)
        print(f"Done: {len(todo) - len(failed)} saved, {len(failed)} failed.")
        for f in failed:
            print(f"  {f}")
        return 0 if not failed else 3

    if args.eval_cmd == "score":
        from .score import load_results, render_markdown, score

        truth = load_truth(args.truth)
        results, meta = load_results(args.results)
        from ..rules.evaluator import load_rule
        rep = score(truth, results, meta, _bar(), load_rule().raw["applicable"])
        md = Path(args.report)
        md.write_text(render_markdown(rep), encoding="utf-8")
        md.with_suffix(".json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
        met = [k for k, v in rep["items"].items() if v["meets_bar"]]
        print(f"Scored {rep['papers_scored']} of {rep['papers_coded']} coded papers, {len(rep['items'])} item types; "
              f"{len(met)} meet the bar. Report: {md} (and {md.with_suffix('.json').name}).")
        return 0

    if args.eval_cmd == "claims":
        from .claims import write_claims

        path = Path(args.claims) if args.claims else _config_dir() / "claims.yaml"
        try:
            written = write_claims(Path(args.report), path, args.approved_by, args.item)
        except ValueError as e:
            print(f"gapcheck: {e}", file=sys.stderr)
            return 2
        print(f"Wrote {len(written)} item type(s) to {path}: {', '.join(written) or 'none met the bar'}.")
        return 0
    return 2
