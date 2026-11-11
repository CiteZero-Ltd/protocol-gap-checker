# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compare saved engine results with the human coding, per item type (technique x step).

No model is called here. The question for each item type is the one the bar asks:
when the engine reads a step as not stated / not specified (outcome 0 or 1), how often
does the human coder agree (precision), and how many of the human's not-specified steps
does it catch (recall)? A step coded 2 or X is "specified" for both sides, as in the rule.

Matching (plan, 10 Nov): the human coding covers the first-described protocol per
technique, so each paper x technique is compared with the engine's earliest base
protocol of that technique (by the position of its anchor sentence). Variants are not
compared. A step the human coded NA, or one the rule does not apply to that technique, is not scored; where the engine nonetheless flags it,
that is counted as an applicability disagreement.

Truth for precision and recall: a "consensus" coder's row when there is one; else the
single coder's row; else, on double-coded papers, the two coders' reading when they
agree, and the case is left out as unresolved when they do not.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from .metrics import cohen_kappa, confusion
from .truth import Truth

CONSENSUS = "consensus"


def not_specified(code) -> bool | None:
    """True for 0 or 1, False for 2 or X, None for NA."""
    if code is None:
        return None
    return code in (0, 1)


# --- engine results -------------------------------------------------------------------
def load_results(results_dir: str | Path) -> tuple[dict[str, dict[int, dict]], dict]:
    """Files named <paper>.run<k>.json (as `gapcheck eval run` writes them), or <paper>.json
    for a single run. Returns {paper: {run: result}} and a description of the set."""
    out: dict[str, dict[int, dict]] = defaultdict(dict)
    keys, rules, hashes = set(), set(), {}
    for f in sorted(Path(results_dir).glob("*.json")):
        stem = f.name[:-5]
        if ".run" in stem:
            paper, _, k = stem.rpartition(".run")
            if not k.isdigit():
                continue
            run = int(k)
        elif "." in stem:
            continue  # e.g. paper.reply.json from --save-reply
        else:
            paper, run = stem, 1
        data = f.read_bytes()
        r = json.loads(data)
        if "protocols" not in r:
            continue
        keys.add(f"{(r.get('model') or {}).get('model_served', 'unknown')}|{r.get('prompt_id', 'unknown')}")
        rules.add(r.get("rule_id"))
        hashes[f.name] = hashlib.sha256(data).hexdigest()
        out[paper][run] = r
    if len(keys) > 1:
        raise ValueError(f"results come from more than one model and prompt ({sorted(keys)}); "
                         "claims are per model and prompt, so score each set on its own.")
    return dict(out), {"model_key": next(iter(keys), None), "rule_ids": sorted(r for r in rules if r),
                       "files": hashes}


def first_protocol(result: dict, technique: str) -> dict | None:
    base = [p for p in result["protocols"] if p["technique"] == technique and not p.get("inherits_from")]
    if not base:
        return None
    return min(base, key=lambda p: (p.get("anchor") or {}).get("start", 10**12))


def engine_code(prot: dict, step: str):
    st = prot["steps"].get(step)
    return None if st is None else st["outcome"]


# --- scoring --------------------------------------------------------------------------
def score(truth: Truth, results: dict[str, dict[int, dict]], results_meta: dict,
          bar: dict, applicable: dict[str, list[str]] | None = None) -> dict:
    """applicable: the rule's technique -> steps table. A step outside it (for example
    detection for FACS) is not scored even if a coder gave it a code; each such cell is
    listed in the warnings, since it means the coding and the rule disagree."""
    by_pt: dict[tuple[str, str], dict[str, object]] = defaultdict(dict)
    warnings = list(truth.warnings)
    for c in truth.codings:
        slot = by_pt[(c.paper, c.technique)]
        if c.coder in slot:
            warnings.append(f"{c.paper} {c.technique}: coder {c.coder} appears twice; first kept.")
            continue
        slot[c.coder] = c

    pairs = defaultdict(list)             # item -> [(engine_pos, truth_pos)]
    hh = defaultdict(lambda: ([], [], [], []))  # item -> (coderA, coderB, engine, engine) on double-coded cases
    retest = defaultdict(lambda: ([], []))
    unresolved = defaultdict(int)
    applicability = defaultdict(int)
    technique_missed, no_results = [], set()
    steps_seen = set()

    for (paper, tech), coders in sorted(by_pt.items()):
        runs = results.get(paper)
        if not runs:
            no_results.add(paper)
            continue
        run1 = runs[min(runs)]
        prot = first_protocol(run1, tech)
        if prot is None:
            technique_missed.append(f"{paper} {tech}")
        prot2 = first_protocol(runs[sorted(runs)[1]], tech) if len(runs) > 1 else None

        cons = next((c for n, c in coders.items() if n.lower() == CONSENSUS), None)
        indep = [coders[n] for n in sorted(coders) if n.lower() != CONSENSUS]
        steps = set().union(*(c.steps for c in coders.values()))
        for step in sorted(steps):
            item = f"{tech}.{step}"
            if applicable is not None and step not in applicable.get(tech, []):
                for c in coders.values():
                    if c.steps.get(step) is not None:
                        warnings.append(f"{paper} {tech}: coder {c.coder} coded {step} = {c.steps[step]}, "
                                        f"but the rule has no {step} step for {tech}; not scored.")
                continue
            steps_seen.add(item)
            e_code = engine_code(prot, step) if prot else 0  # technique not found: nothing specified
            e_pos = not_specified(e_code if e_code is not None else 0)

            if cons is not None and step in cons.steps:
                t_pos = not_specified(cons.steps[step])
            else:
                vals = {not_specified(c.steps[step]) for c in indep if step in c.steps}
                t_pos = vals.pop() if len(vals) == 1 else ("unresolved" if vals else None)
            if t_pos == "unresolved":
                unresolved[item] += 1
            elif t_pos is None:
                if prot and prot["steps"].get(step, {}).get("rule_result") == "possible_gap":
                    applicability[item] += 1
            else:
                pairs[item].append((e_pos, t_pos))

            if len(indep) >= 2:
                a, b = indep[0].steps.get(step), indep[1].steps.get(step)
                if a is not None and b is not None:  # both coded and neither NA
                    A, B, E1, E2 = hh[item]
                    A.append(not_specified(a)); B.append(not_specified(b))
                    E1.append(e_pos); E2.append(e_pos)

            if len(runs) > 1:
                c2 = engine_code(prot2, step) if prot2 else 0
                r1, r2 = retest[item]
                r1.append(e_pos); r2.append(not_specified(c2 if c2 is not None else 0))

    items = {}
    for item in sorted(steps_seen):
        cm = confusion(pairs[item])
        A, B, E, _ = hh[item]
        k_hh = cohen_kappa(A, B)
        k_ea, k_eb = cohen_kappa(E, A), cohen_kappa(E, B)
        k_e = (k_ea + k_eb) / 2 if k_ea is not None and k_eb is not None else None
        r1, r2 = retest[item]
        checks = {
            "n": cm["n"] >= bar["n_min"],
            "precision": cm["precision"] is not None and cm["precision"] >= bar["precision_min"],
            "precision_ci_lower": cm["precision_ci95"] is not None
                                  and cm["precision_ci95"][0] >= bar["precision_ci_lower_min"],
            "recall": cm["recall"] is not None and cm["recall"] >= bar["recall_min"],
            "kappa": (not bar.get("kappa_not_worse_than_human_human", True))
                     or (k_hh is not None and k_e is not None and k_e >= k_hh),
        }
        items[item] = {
            **cm,
            "double_coded_n": len(A),
            "kappa_human_human": k_hh,
            "kappa_engine_vs_coders": [k_ea, k_eb],
            "kappa_engine_mean": k_e,
            "unresolved": unresolved[item],
            "applicability_disagreements": applicability[item],
            "retest_n": len(r1),
            "retest_agreement": (sum(x == y for x, y in zip(r1, r2)) / len(r1)) if r1 else None,
            "retest_kappa": cohen_kappa(r1, r2),
            "checks": checks,
            "meets_bar": all(checks.values()),
        }

    papers = {p for p, _ in by_pt}
    return {
        "report": "protocol-gap-checker evaluation",
        "date": date.today().isoformat(),
        "synthetic": truth.synthetic,
        "model_key": results_meta.get("model_key"),
        "rule_ids": results_meta.get("rule_ids"),
        "bar": bar,
        "truth_files": truth.files,
        "result_files": results_meta.get("files"),
        "papers_coded": len(papers),
        "papers_scored": len(papers - no_results),
        "papers_without_results": sorted(no_results),
        "techniques_not_found_by_engine": technique_missed,
        "items": items,
        "warnings": warnings,
    }


# --- report ---------------------------------------------------------------------------
def _f(x, nd=2):
    return "–" if x is None else f"{x:.{nd}f}"


def render_markdown(rep: dict) -> str:
    L = []
    L.append(f"# Evaluation report, {rep['date']}")
    if rep["synthetic"]:
        L.append("\n**SYNTHETIC TEST DATA. These numbers say nothing about accuracy.**")
    b = rep["bar"]
    L.append(f"\nModel and prompt: `{rep['model_key']}`. Rule: {', '.join(rep['rule_ids']) or '–'}.")
    L.append(f"Papers coded: {rep['papers_coded']}; scored: {rep['papers_scored']}; "
             f"without engine results: {len(rep['papers_without_results'])}.")
    L.append(f"\nBar: precision ≥ {b['precision_min']} with 95% CI lower bound ≥ {b['precision_ci_lower_min']}, "
             f"recall ≥ {b['recall_min']}, n ≥ {b['n_min']}, engine–coder kappa not below coder–coder kappa. "
             "Positive = the step is not stated or not specified (code 0 or 1).")
    met = [k for k, v in rep["items"].items() if v["meets_bar"]]
    L.append(f"\nItem types meeting the bar: {', '.join(met) if met else 'none'}. "
             "Meeting the bar does not change the output; claims.yaml changes only after sign-off.")
    L.append("\n| Item | n | TP | FP | FN | TN | Precision (95% CI) | Recall | κ coders | κ engine | "
             "Retest agree | Unresolved | NA flagged | Meets bar | Fails on |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for k, v in rep["items"].items():
        ci = v["precision_ci95"]
        prec = f"{_f(v['precision'])} ({_f(ci[0])}–{_f(ci[1])})" if ci else "–"
        fails = ", ".join(c for c, ok in v["checks"].items() if not ok) or ""
        L.append(f"| {k} | {v['n']} | {v['tp']} | {v['fp']} | {v['fn']} | {v['tn']} | {prec} | {_f(v['recall'])} | "
                 f"{_f(v['kappa_human_human'])} (n={v['double_coded_n']}) | {_f(v['kappa_engine_mean'])} | "
                 f"{_f(v['retest_agreement'])} (n={v['retest_n']}) | {v['unresolved']} | "
                 f"{v['applicability_disagreements']} | {'yes' if v['meets_bar'] else 'no'} | {fails} |")
    if rep["techniques_not_found_by_engine"]:
        L.append("\nTechniques the coders found and the engine did not (their steps count as not specified "
                 "by the engine): " + "; ".join(rep["techniques_not_found_by_engine"]) + ".")
    if rep["papers_without_results"]:
        L.append("\nCoded papers with no engine result (not scored): " + ", ".join(rep["papers_without_results"]) + ".")
    L.append("\nκ coders: Cohen's kappa between the two coders on double-coded papers. κ engine: the mean of the "
             "engine's kappa against each of those coders, on the same cases. Retest: agreement between two engine "
             "runs on the same paper. NA flagged: steps a coder marked not applicable where the engine reported "
             "a possible gap (not in precision or recall).")
    if rep["warnings"]:
        L.append(f"\n## Warnings ({len(rep['warnings'])})\n")
        L += [f"- {w}" for w in rep["warnings"][:200]]
        if len(rep["warnings"]) > 200:
            L.append(f"- … {len(rep['warnings']) - 200} more in the JSON report")
    L.append("\n## Files\n")
    L += [f"- truth `{n}` sha256 `{h}`" for n, h in rep["truth_files"].items()]
    L.append(f"- {len(rep['result_files'] or {})} engine result files (hashes in the JSON report)")
    return "\n".join(L) + "\n"
