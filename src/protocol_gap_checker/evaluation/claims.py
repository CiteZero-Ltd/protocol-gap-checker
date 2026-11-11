# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Write measured item types into config/claims.yaml, after sign-off.

Refuses: a synthetic report; fewer than two distinct named approvers (decided 10 Nov:
Amit and Rami sign off); a report whose bar differs from the one in claims.yaml. Only item
types that meet every part of the bar are written. Each entry records the numbers, the
truth and report hashes, the approvers and the date, so a claim can be traced back.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import yaml


def write_claims(report_path: Path, claims_path: Path, approved_by: list[str],
                 items: list[str] | None = None) -> list[str]:
    raw = report_path.read_bytes()
    rep = json.loads(raw)
    if rep.get("synthetic"):
        raise ValueError("this report is from synthetic test data; it cannot support a claim.")
    names = sorted({a.strip() for a in approved_by if a.strip()})
    if len(names) < 2:
        raise ValueError("claims need sign-off by two named people (--approved-by twice).")
    text = claims_path.read_text(encoding="utf-8")
    doc = yaml.safe_load(text) or {}
    if doc.get("bar") != rep.get("bar"):
        raise ValueError("the report was scored against a different bar from the one in claims.yaml.")
    key = rep.get("model_key")
    if not key or key.startswith("unknown"):
        raise ValueError("the report does not say which model and prompt produced the results.")

    passing = [k for k, v in rep["items"].items() if v["meets_bar"]]
    chosen = passing if items is None else [i for i in items if i in passing]
    refused = [] if items is None else [i for i in items if i not in passing]
    if refused:
        raise ValueError(f"these item types do not meet the bar and cannot be claimed: {', '.join(refused)}")
    if not chosen:
        return []

    entry_common = {
        "report_sha256": hashlib.sha256(raw).hexdigest(),
        "ground_truth_sha256": rep["truth_files"],
        "rule_ids": rep["rule_ids"],
        "approved_by": names,
        "signed_off": date.today().isoformat(),
    }
    measured = doc.get("measured") or {}
    block = measured.get(key) or {}
    for item in chosen:
        v = rep["items"][item]
        block[item] = {"precision": round(v["precision"], 3), "ci_lower": round(v["precision_ci95"][0], 3),
                       "recall": round(v["recall"], 3), "n": v["n"],
                       "kappa_engine": round(v["kappa_engine_mean"], 3),
                       "kappa_human_human": round(v["kappa_human_human"], 3), **entry_common}
    measured[key] = block

    # keep the explanatory header comments; replace only the measured block
    head = text.split("\nmeasured:", 1)[0].rstrip()
    body = yaml.safe_dump({"measured": measured}, sort_keys=True, allow_unicode=True, width=100)
    claims_path.write_text(head + "\n\n" + body, encoding="utf-8")
    return chosen
