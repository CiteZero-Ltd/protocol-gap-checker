# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Evaluation harness arithmetic on SYNTHETIC toy workbooks built here, in a toy_truth folder.

Nothing in this file is ground truth. The loader refuses these workbooks unless the test
passes allow_synthetic=True, and the claims writer refuses any synthetic report.
"""

import json
from pathlib import Path

import pytest
import yaml

openpyxl = pytest.importorskip("openpyxl")

from protocol_gap_checker.evaluation.claims import write_claims  # noqa: E402
from protocol_gap_checker.evaluation.metrics import cohen_kappa, confusion, wilson_interval  # noqa: E402
from protocol_gap_checker.evaluation.run import find_paper, inside_repository, plan  # noqa: E402
from protocol_gap_checker.evaluation.score import load_results, score  # noqa: E402
from protocol_gap_checker.evaluation.truth import STEP_COLUMNS, SyntheticTruthRefused, load_truth  # noqa: E402
from protocol_gap_checker.rules.evaluator import _config_dir, load_rule  # noqa: E402

BAR = yaml.safe_load((_config_dir() / "claims.yaml").read_text())["bar"]
PROT_HEAD = ["Paper ID", "Technique", "Sample", "Directly labelled only", "More versions",
             "Automated / outsourced", "Borrowed from another protocol", *STEP_COLUMNS, "Where found", "Notes"]


def workbook(folder: Path, name: str, coder: str, rows: list[tuple], synthetic=True) -> Path:
    """rows: (paper, technique, {step: code})"""
    wb = openpyxl.Workbook()
    wb.active.title = "Read me"
    wb["Read me"].append(["SYNTHETIC toy workbook for tests" if synthetic else "Coding workbook"])
    papers = wb.create_sheet("Papers")
    papers.append(["Paper ID", "Coder"])
    papers.append(["EXAMPLE-1", "XX"])
    prots = wb.create_sheet("Protocols")
    prots.append(PROT_HEAD)
    prots.append(["EXAMPLE-1", "WB"] + [""] * 5 + ["2"] * len(STEP_COLUMNS))
    for paper in dict.fromkeys(r[0] for r in rows):
        papers.append([paper, coder])
    for paper, tech, codes in rows:
        prots.append([paper, tech, "tissue slices", "no", "no", "no", "no"]
                     + [codes.get(step, "") for step in STEP_COLUMNS.values()])
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    wb.save(p)
    return p


def result(technique_steps: dict[str, dict[str, object]], model="test-model") -> dict:
    """A minimal engine result: one base protocol per technique, steps -> outcome."""
    prots = []
    for i, (tech, steps) in enumerate(technique_steps.items()):
        prots.append({"protocol_id": f"P{i + 1}", "technique": tech, "inherits_from": None,
                      "anchor": {"start": i * 100},
                      "steps": {s: {"outcome": o, "rule_result": "pass" if o == 2 else "possible_gap"}
                                for s, o in steps.items()}})
    return {"protocols": prots, "model": {"model_served": model}, "prompt_id": "methods-extract-v1",
            "rule_id": "completeness-2026-09-29"}


# --- metrics ---------------------------------------------------------------------------
def test_wilson_interval_matches_hand_calculation():
    lo, hi = wilson_interval(9, 10)
    assert round(lo, 4) == 0.5958 and round(hi, 4) == 0.9821
    assert wilson_interval(0, 0) is None


def test_kappa_hand_example_and_undefined_case():
    assert cohen_kappa([1, 1, 0, 0], [1, 0, 0, 0]) == pytest.approx(0.5)
    assert cohen_kappa([1, 1], [1, 1]) is None
    assert cohen_kappa([], []) is None


def test_confusion_counts():
    c = confusion([(True, True), (True, False), (False, True), (False, False), (True, True)])
    assert (c["tp"], c["fp"], c["fn"], c["tn"]) == (2, 1, 1, 1)
    assert c["precision"] == pytest.approx(2 / 3) and c["recall"] == pytest.approx(2 / 3)


# --- loader ----------------------------------------------------------------------------
def test_synthetic_workbook_refused_as_ground_truth(tmp_path):
    p = workbook(tmp_path / "toy_truth", "a.xlsx", "AA", [("PAPER1", "WB", {"blocking": "0"})])
    with pytest.raises(SyntheticTruthRefused):
        load_truth([p])
    # a toy_truth folder is refused even when the Read me does not say SYNTHETIC
    q = workbook(tmp_path / "toy_truth", "b.xlsx", "AA", [("PAPER1", "WB", {"blocking": "0"})], synthetic=False)
    with pytest.raises(SyntheticTruthRefused):
        load_truth([q])


def test_loader_skips_examples_reads_codes_and_warns(tmp_path):
    p = workbook(tmp_path / "toy_truth", "a.xlsx", "AA", [
        ("PAPER1", "WB", {"blocking": "X", "washes": 1, "detection": "NA", "primary_incubation": "maybe"}),
        ("PAPER1", "WB", {"blocking": "2"}),
    ])
    t = load_truth([p], allow_synthetic=True)
    assert t.synthetic and len(t.codings) == 1
    c = t.codings[0]
    assert c.paper == "PAPER1" and c.coder == "AA"
    assert c.steps["blocking"] == "X" and c.steps["washes"] == 1 and c.steps["detection"] is None
    assert "primary_incubation" not in c.steps
    assert any("not 0/1/2/X/NA" in w for w in t.warnings)
    assert any("second WB row" in w for w in t.warnings)


# --- scoring ---------------------------------------------------------------------------
def toy_set(tmp_path):
    d = tmp_path / "toy_truth"
    a = workbook(d, "coder_a.xlsx", "AA", [
        ("P1", "WB", {"blocking": "0", "washes": "2", "detection": "1"}),
        ("P2", "WB", {"blocking": "2", "washes": "0", "detection": "2"}),
        ("P3", "FACS", {"blocking": "1", "detection": "2"}),   # FACS has no detection step in the rule
    ])
    b = workbook(d, "coder_b.xlsx", "BB", [
        ("P1", "WB", {"blocking": "0", "washes": "1", "detection": "1"}),  # disagrees on washes
    ])
    truth = load_truth([a, b], allow_synthetic=True)
    results = {
        "P1": {1: result({"WB": {"blocking": 0, "washes": 2, "detection": 0}}),
               2: result({"WB": {"blocking": 0, "washes": 1, "detection": 0}})},
        "P2": {1: result({"WB": {"blocking": 1, "washes": 0, "detection": 2}})},
        "P3": {1: result({})},   # engine found no FACS protocol
    }
    meta = {"model_key": "test-model|methods-extract-v1", "rule_ids": ["completeness-2026-09-29"], "files": {}}
    return score(truth, results, meta, BAR, load_rule().raw["applicable"])


def test_scoring_by_hand(tmp_path):
    rep = toy_set(tmp_path)
    it = rep["items"]
    assert rep["synthetic"] is True
    # WB.blocking: P1 truth pos (both coders 0), engine pos -> TP; P2 truth neg (2), engine pos (1) -> FP
    b = it["WB.blocking"]
    assert (b["tp"], b["fp"], b["fn"], b["tn"]) == (1, 1, 0, 0)
    # WB.washes: P1 coders disagree (2 vs 1) -> unresolved; P2 truth pos, engine pos -> TP
    w = it["WB.washes"]
    assert w["unresolved"] == 1 and (w["tp"], w["n"]) == (1, 1)
    # WB.detection: P1 TP (1 vs engine 0), P2 TN
    d = it["WB.detection"]
    assert (d["tp"], d["tn"]) == (1, 1) and d["precision"] == 1.0 and d["recall"] == 1.0
    # FACS.blocking: engine found no FACS protocol -> engine 'not specified' -> TP against code 1
    assert it["FACS.blocking"]["tp"] == 1
    assert "P3 FACS" in rep["techniques_not_found_by_engine"]


def test_steps_outside_the_rule_are_not_scored_but_reported(tmp_path):
    rep = toy_set(tmp_path)
    assert "FACS.detection" not in rep["items"]
    assert any("no detection step for FACS" in w for w in rep["warnings"])


def test_human_human_and_retest_agreement(tmp_path):
    it = toy_set(tmp_path)["items"]
    # double-coded P1 only: one case per item, so kappa is undefined and the bar cannot be met
    assert it["WB.blocking"]["double_coded_n"] == 1
    assert it["WB.blocking"]["kappa_human_human"] is None
    assert it["WB.blocking"]["checks"]["kappa"] is False
    # P1 run 1 vs run 2: washes 2 -> 1 changes the reading; blocking stays the same
    assert it["WB.washes"]["retest_n"] == 1 and it["WB.washes"]["retest_agreement"] == 0.0
    assert it["WB.blocking"]["retest_agreement"] == 1.0


def test_nothing_meets_the_bar_on_a_few_cases(tmp_path):
    assert not any(v["meets_bar"] for v in toy_set(tmp_path)["items"].values())


def test_results_from_two_models_are_refused(tmp_path):
    (tmp_path / "A.run1.json").write_text(json.dumps(result({"WB": {}}, model="m1")))
    (tmp_path / "B.run1.json").write_text(json.dumps(result({"WB": {}}, model="m2")))
    with pytest.raises(ValueError, match="more than one model"):
        load_results(tmp_path)


def test_results_loader_reads_runs_and_ignores_other_files(tmp_path):
    (tmp_path / "A.run1.json").write_text(json.dumps(result({"WB": {}})))
    (tmp_path / "A.run2.json").write_text(json.dumps(result({"WB": {}})))
    (tmp_path / "A.run3.failed.json").write_text(json.dumps({"error": "x"}))
    (tmp_path / "A.reply.json").write_text(json.dumps({"meta": {}}))
    res, meta = load_results(tmp_path)
    assert sorted(res["A"]) == [1, 2] and meta["model_key"] == "test-model|methods-extract-v1"


# --- claims ----------------------------------------------------------------------------
def _passing_report(synthetic: bool) -> dict:
    return {"synthetic": synthetic, "bar": BAR, "model_key": "test-model|methods-extract-v1",
            "rule_ids": ["completeness-2026-09-29"], "truth_files": {"x.xlsx": "0" * 64},
            "items": {"WB.blocking": {"meets_bar": True, "precision": 0.95, "precision_ci95": [0.85, 0.99],
                                      "recall": 0.8, "n": 40, "kappa_engine_mean": 0.8, "kappa_human_human": 0.7},
                      "WB.washes": {"meets_bar": False}}}


def _claims_copy(tmp_path) -> Path:
    p = tmp_path / "claims.yaml"
    p.write_text((_config_dir() / "claims.yaml").read_text())
    return p


def test_claims_refuse_synthetic_report_and_single_approver(tmp_path):
    claims = _claims_copy(tmp_path)
    rep = tmp_path / "r.json"
    rep.write_text(json.dumps(_passing_report(synthetic=True)))
    with pytest.raises(ValueError, match="synthetic"):
        write_claims(rep, claims, ["A", "B"])
    rep.write_text(json.dumps(_passing_report(synthetic=False)))
    with pytest.raises(ValueError, match="two named people"):
        write_claims(rep, claims, ["A", "A "])
    with pytest.raises(ValueError, match="do not meet the bar"):
        write_claims(rep, claims, ["A", "B"], ["WB.washes"])


def test_claims_written_only_for_passing_items_and_bar_kept(tmp_path):
    claims = _claims_copy(tmp_path)
    rep = tmp_path / "r.json"
    rep.write_text(json.dumps(_passing_report(synthetic=False)))
    assert write_claims(rep, claims, ["Reviewer One", "Reviewer Two"]) == ["WB.blocking"]
    doc = yaml.safe_load(claims.read_text())
    assert doc["bar"] == BAR
    entry = doc["measured"]["test-model|methods-extract-v1"]["WB.blocking"]
    assert entry["n"] == 40 and entry["approved_by"] == ["Reviewer One", "Reviewer Two"]
    assert "WB.washes" not in doc["measured"]["test-model|methods-extract-v1"]
    assert "Written ONLY by the evaluation harness" in claims.read_text()


# --- run planning (no model calls) -------------------------------------------------------
def test_run_plan_finds_files_supplements_and_resumes(tmp_path):
    papers, out = tmp_path / "papers", tmp_path / "out"
    papers.mkdir(); out.mkdir()
    (papers / "PMC1.pdf").write_bytes(b"%PDF")
    (papers / "PMC1.xml").write_text("<article/>")
    (papers / "PMC1_supp1.txt").write_text("s")
    main, supps = find_paper(papers, "PMC1")
    assert main.name == "PMC1.xml" and [s.name for s in supps] == ["PMC1_supp1.txt"]
    (out / "PMC1.run1.json").write_text("{}")
    todo, missing = plan(papers, out, ["PMC1", "PMC2"], runs=2)
    assert [(t[0], t[1]) for t in todo] == [("PMC1", 2)] and missing == ["PMC2"]


def test_results_folder_inside_repository_is_refused(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    assert inside_repository(repo / "out")
    assert not inside_repository(tmp_path)


# --- the guided form's CSV export (A-0030) ------------------------------------------------
CSV_HEAD = ["Paper ID", "Coder", "Technique", "Sample", "Mode", *STEP_COLUMNS, "Seconds"]


def form_csv(folder: Path, name: str, rows: list[tuple], head=CSV_HEAD) -> Path:
    """rows: (paper, coder, technique, mode, {step: code}). Written as Excel would, with a BOM."""
    import csv
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    with p.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        for paper, coder, tech, mode, codes in rows:
            w.writerow([paper, coder, tech, "tissue slices", mode]
                       + [codes.get(step, "NA") for step in STEP_COLUMNS.values()] + ["1800"])
    return p


def test_form_csv_reads_codes_maps_flow_and_leaves_out_verify_rows(tmp_path):
    p = form_csv(tmp_path / "toy_truth", "blind30_AB_2026-11-20.csv", [
        ("PAPER1", "AB", "WB", "blind", {"blocking": "2", "washes": "0", "detection": "1", "fixation": "NA"}),
        ("PAPER1", "AB", "flow cytometry", "blind", {"blocking": "X", "washes": ""}),
        ("PAPER2", "AB", "IHC", "verify", {"blocking": "2"}),
        ("EXAMPLE-1", "AB", "WB", "blind", {}),
    ])
    t = load_truth([p], allow_synthetic=True)
    assert [(c.paper, c.technique, c.coder) for c in t.codings] == [("PAPER1", "WB", "AB"), ("PAPER1", "FACS", "AB")]
    wb_, facs = t.codings
    assert wb_.steps["blocking"] == 2 and wb_.steps["washes"] == 0 and wb_.steps["fixation"] is None
    assert facs.steps["blocking"] == "X" and "washes" not in facs.steps
    assert any("'Washes' left blank" in w for w in t.warnings)
    assert any("1 verification-mode row(s) left out" in w for w in t.warnings)


def test_form_csv_coder_and_mode_from_file_name_other_tables_skipped(tmp_path):
    d = tmp_path / "toy_truth"
    d.mkdir(parents=True)
    steps = ",".join(STEP_COLUMNS)
    (d / "blind30_RB_2026-11-20.csv").write_text(   # no Coder or Mode column: both come from the name
        f"Paper ID,Technique,Sample,{steps}\nP1,WB,protein extract,NA,NA,NA,1,2,2,0,2,NA\n", encoding="utf-8")
    form_csv(d, "verify_batch1_AB_2026-11-20.csv", [("P2", "AB", "WB", "", {"blocking": "2"})])
    (d / "blind30_RB_2026-11-20_antibodies.csv").write_text("Paper ID,Target\nP1,Ki-67\n", encoding="utf-8")
    t = load_truth([d], allow_synthetic=True)   # a folder: every .csv in it
    assert [(c.paper, c.coder) for c in t.codings] == [("P1", "RB")]
    assert any("not a Protocols export" in w for w in t.warnings)
    assert any("verify_batch1" in w and "left out" in w for w in t.warnings)


def test_form_csv_synthetic_refused_and_consensus_scored(tmp_path):
    p = form_csv(tmp_path / "toy_truth", "blind30_AA_x.csv", [("P1", "AA", "WB", "blind", {"blocking": "0"})])
    with pytest.raises(SyntheticTruthRefused):
        load_truth([p])
    q = form_csv(tmp_path / "elsewhere", "x.csv", [("P1", "AA", "WB", "synthetic", {"blocking": "0"})])
    with pytest.raises(SyntheticTruthRefused):
        load_truth([q])
    # two coders disagree on blocking; the consensus row in the same file decides it
    r = form_csv(tmp_path / "toy_truth", "double.csv", [
        ("P1", "AA", "WB", "blind", {"blocking": "0", "washes": "2", "detection": "2"}),
        ("P1", "BB", "WB", "blind", {"blocking": "2", "washes": "2", "detection": "2"}),
        ("P1", "consensus", "WB", "blind", {"blocking": "0", "washes": "2", "detection": "2"}),
    ])
    truth = load_truth([r], allow_synthetic=True)
    assert sorted(c.coder for c in truth.codings) == ["AA", "BB", "consensus"]
    meta = {"model_key": "test-model|methods-extract-v1", "rule_ids": ["completeness-2026-09-29"], "files": {}}
    rep = score(truth, {"P1": {1: result({"WB": {"blocking": 0, "washes": 2, "detection": 2}})}}, meta, BAR,
                load_rule().raw["applicable"])
    assert rep["items"]["WB.blocking"]["tp"] == 1   # consensus says not stated; the engine flagged it
