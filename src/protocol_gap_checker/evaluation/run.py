# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run the engine over a folder of papers and save one result file per paper per run.

This is the only part of the evaluation that calls the model, so it costs money. It
says how many calls it will make and stops unless told to go ahead.

Papers are found by Paper ID: <ID>.xml, <ID>.nxml, <ID>.pdf or <ID>.txt (first found in
that order), plus any <ID>_supp* files as supplements. Results are written as
<ID>.run<k>.json; existing ones are kept, so an interrupted run resumes.

Results quote the papers, so the output folder must be outside this repository.
"""

from __future__ import annotations

import json
from pathlib import Path

MAIN_EXT = (".xml", ".nxml", ".pdf", ".txt")
COST_PER_RUN = (0.30, 0.60)  # US$, Opus 5.5 at effort high, from the November trial


def find_paper(papers_dir: Path, pid: str) -> tuple[Path | None, list[Path]]:
    main = next((papers_dir / f"{pid}{e}" for e in MAIN_EXT if (papers_dir / f"{pid}{e}").is_file()), None)
    supps = sorted(p for p in papers_dir.glob(f"{pid}_supp*") if p.is_file())
    return main, supps


def inside_repository(path: Path) -> bool:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / ".git").exists() and (parent / "pyproject.toml").is_file():
            try:
                path.resolve().relative_to(parent)
                return True
            except ValueError:
                return False
    return False


def plan(papers_dir: Path, out_dir: Path, paper_ids: list[str], runs: int):
    todo, missing = [], []
    for pid in paper_ids:
        main, supps = find_paper(papers_dir, pid)
        if main is None:
            missing.append(pid)
            continue
        for k in range(1, runs + 1):
            if not (out_dir / f"{pid}.run{k}.json").exists():
                todo.append((pid, k, main, supps))
    return todo, missing


def execute(todo, out_dir: Path, model: str, effort: str, check_file, log=print) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    failed = []
    for i, (pid, k, main, supps) in enumerate(todo, 1):
        log(f"[{i}/{len(todo)}] {pid} run {k} ({main.name}{' + ' + str(len(supps)) + ' supplement(s)' if supps else ''})")
        try:
            result, meta, error = check_file(main, supps, model, effort)
        except Exception as e:  # keep going; one bad file should not lose the batch
            result, meta, error = None, {}, f"{type(e).__name__}: {e}"
        if error:
            failed.append(f"{pid} run {k}: {error}")
            (out_dir / f"{pid}.run{k}.failed.json").write_text(
                json.dumps({"error": error, "model": meta}, indent=1), encoding="utf-8")
            continue
        (out_dir / f"{pid}.run{k}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False),
                                                    encoding="utf-8")
    return failed
