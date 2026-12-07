# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The completeness rule of 2026-09-29: one test per branch, then parity with the reference rule.

All papers here are synthetic and exist only inside these tests.
"""

import random
from pathlib import Path

import pytest

from protocol_gap_checker.rules import Antibody, Paper, Protocol, evaluate_paper, load_rule

from .reference_rule import reference_paper

RULE = load_rule(Path(__file__).parents[1] / "config" / "rules" / "completeness-2026-09-29.yaml")
STEPS = RULE.steps


def run(technique, outcomes, antibodies=(), prep=None, sample=None):
    paper = Paper("P", [Protocol("p1", technique, prep, sample, dict(outcomes))], list(antibodies))
    res = evaluate_paper(paper, RULE)
    return res, {s.step: s for s in res.protocols[0].steps}


def unconj(t):
    return Antibody("primary", t, None)


def fluor(t):
    return Antibody("primary", t, "fluorochrome")


ALL2 = {s: 2 for s in STEPS}


# --- applicability (coding guide 5.1) ---------------------------------------------

def test_wb_has_no_fixation_retrieval_perm_or_section():
    _, s = run("WB", ALL2, [unconj("WB")])
    for step in ("fixation", "retrieval", "permeabilization", "section_thickness"):
        assert not s[step].applicable


def test_facs_has_fixation_and_perm_but_no_detection_retrieval_or_section():
    _, s = run("FACS", ALL2, [fluor("FACS")], sample="cells_in_suspension")
    assert s["fixation"].applicable and s["permeabilization"].applicable
    for step in ("detection", "retrieval", "section_thickness"):
        assert not s[step].applicable


def test_icc_has_no_retrieval_or_section():
    _, s = run("ICC", ALL2, [unconj("ICC")], sample="cultured_cells")
    assert not s["retrieval"].applicable and not s["section_thickness"].applicable


def test_if_retrieval_and_section_only_on_tissue():
    _, cells = run("IF", ALL2, [unconj("IF")], sample="cultured_cells")
    _, tissue = run("IF", ALL2, [unconj("IF")], sample="tissue_slices")
    assert not cells["retrieval"].applicable and not cells["section_thickness"].applicable
    assert tissue["retrieval"].applicable and tissue["section_thickness"].applicable


def test_secondary_not_applicable_when_all_directly_labelled_and_none_mentioned():
    out = dict(ALL2, secondary_incubation=0)
    _, s = run("IF", out, [fluor("IF"), fluor("IF")], sample="cultured_cells")
    assert not s["secondary_incubation"].applicable


def test_secondary_applicable_when_mentioned_even_if_primaries_labelled():
    out = dict(ALL2, secondary_incubation=1)
    _, s = run("IF", out, [fluor("IF")], sample="cultured_cells")
    assert s["secondary_incubation"].applicable


# --- essential steps ----------------------------------------------------------------

@pytest.mark.parametrize("t,essentials", [
    ("WB", {"blocking", "primary_incubation", "detection"}),
    ("FACS", {"primary_incubation"}),
    ("IHC", {"fixation", "blocking", "primary_incubation", "detection"}),
])
def test_unconditional_essentials(t, essentials):
    _, s = run(t, ALL2, [fluor(t)], prep="frozen_fixed", sample="tissue_slices")
    got = {k for k, v in s.items() if v.essential and k not in ("secondary_incubation", "retrieval")}
    assert got == essentials


def test_retrieval_essential_on_ffpe_not_on_frozen():
    _, ffpe = run("IHC", ALL2, [unconj("IHC")], prep="ffpe", sample="tissue_slices")
    _, frozen = run("IHC", ALL2, [unconj("IHC")], prep="frozen_fixed", sample="tissue_slices")
    assert ffpe["retrieval"].essential and not frozen["retrieval"].essential


def test_secondary_essential_with_unconjugated_or_biotin_primary():
    _, a = run("WB", ALL2, [unconj("WB")])
    _, b = run("WB", ALL2, [Antibody("primary", "WB", "biotin")])
    _, c = run("WB", ALL2, [Antibody("primary", "WB", "enzyme")])
    assert a["secondary_incubation"].essential and b["secondary_incubation"].essential
    assert not c["secondary_incubation"].essential


def test_secondary_essential_by_default_when_no_primary_recorded():
    _, s = run("WB", ALL2, [])
    assert s["secondary_incubation"].essential


def test_facs_secondary_decided_at_paper_level():
    _, none = run("FACS", ALL2, [fluor("FACS")])
    _, sec = run("FACS", ALL2, [fluor("FACS"), Antibody("secondary", "FACS", "fluorochrome")])
    _, bio = run("FACS", ALL2, [Antibody("primary", "FACS", "biotin")])
    assert not none["secondary_incubation"].essential
    assert sec["secondary_incubation"].essential and bio["secondary_incubation"].essential


def test_oligo_primaries_are_not_scored():
    # An oligo-barcoded primary alone counts as "no primary recorded" -> secondary essential.
    _, s = run("WB", ALL2, [Antibody("primary", "WB", "oligo")])
    assert s["secondary_incubation"].essential


# --- pass rule ----------------------------------------------------------------------

def test_essential_named_only_fails_and_specified_passes():
    _, s = run("WB", dict(ALL2, blocking=1), [unconj("WB")])
    assert not s["blocking"].passes["main"]
    _, s = run("WB", ALL2, [unconj("WB")])
    assert s["blocking"].passes["main"]


def test_washes_named_only_passes_absent_fails():
    _, named = run("WB", dict(ALL2, washes=1), [unconj("WB")])
    _, absent = run("WB", dict(ALL2, washes=0), [unconj("WB")])
    assert named["washes"].passes["main"] and not absent["washes"].passes["main"]


def test_nonessential_named_only_fails_absent_passes():
    base = dict(ALL2, retrieval=0)
    _, absent = run("IHC", base, [unconj("IHC")], prep="frozen_fixed", sample="tissue_slices")
    _, named = run("IHC", dict(base, permeabilization=1), [unconj("IHC")], prep="frozen_fixed",
                   sample="tissue_slices")
    assert absent["retrieval"].passes["main"]
    assert not named["permeabilization"].passes["main"]


def test_stated_not_done_counts_as_specified():
    _, s = run("WB", dict(ALL2, blocking="X"), [unconj("WB")])
    assert s["blocking"].outcome == 2 and s["blocking"].passes["main"]


def test_sensitivities():
    res, s = run("WB", dict(ALL2, washes=1), [unconj("WB")])
    assert s["washes"].passes == {"main": True, "washspec": False, "washfree": True}
    res, s = run("WB", dict(ALL2, washes=0), [unconj("WB")])
    assert s["washes"].passes == {"main": False, "washspec": False, "washfree": True}


def test_fully_reproducible_needs_identified_primaries():
    ab_ok = Antibody("primary", "WB", None, vendor="Acme", catalogue="A1")
    ab_rrid = Antibody("primary", "WB", None, rrid="AB_0000001")
    ab_bad = Antibody("primary", "WB", None, vendor="Acme")
    for abs_, expected in (([ab_ok, ab_rrid], True), ([ab_ok, ab_bad], False)):
        res, _ = run("WB", ALL2, abs_)
        assert res.all_protocols_complete() and res.fully_reproducible() is expected


def test_bad_outcome_is_refused():
    with pytest.raises(ValueError):
        run("WB", dict(ALL2, blocking=3), [unconj("WB")])


# --- parity with the reference rule -------------------------------------------------

PREPS = ["ffpe", "frozen_fixed", "tissue_microarray", "archival_clinical", "cultured_cells",
         "cell_suspension", "tissue_lysate", None]
SAMPLES = ["tissue_slices", "cultured_cells", "cells_in_suspension", "protein_extract", None]
CONJ = [None, "fluorochrome", "enzyme", "biotin", "metal", "oligo"]


def random_paper(rng, i):
    techniques = rng.sample(["WB", "IHC", "IF", "ICC", "FACS"], rng.randint(1, 3))
    protocols, antibodies = [], []
    for j, t in enumerate(techniques):
        for k in range(rng.randint(1, 2)):
            out = {s: rng.choice([0, 1, 2]) for s in STEPS}
            protocols.append(Protocol(f"{i}-{j}-{k}", t, rng.choice(PREPS), rng.choice(SAMPLES), out))
        for _ in range(rng.randint(0, 3)):
            antibodies.append(Antibody("primary", t, rng.choice(CONJ)))
        if rng.random() < 0.4:
            antibodies.append(Antibody("secondary", t, rng.choice(CONJ)))
    if rng.random() < 0.2:
        antibodies.append(Antibody("primary", None, rng.choice(CONJ)))
    return Paper(f"paper{i}", protocols, antibodies)


def test_parity_with_reference_rule_on_5000_synthetic_papers():
    rng = random.Random(20261110)
    for i in range(5000):
        paper = random_paper(rng, i)
        res = evaluate_paper(paper, RULE)
        # Feed the reference only the steps the evaluator found applicable, as the audit's
        # steps table held only applicable steps.
        prot_by_id = {p.protocol_id: p for p in paper.protocols}
        rows = [
            {"protocol_id": pr.protocol_id, "technique": pr.technique, "step": s.step,
             "outcome": s.outcome, "prep_type": prot_by_id[pr.protocol_id].prep_type}
            for pr in res.protocols for s in pr.steps if s.applicable
        ]
        abs_ = [{"role": a.role, "technique": a.technique, "conjugate_type": a.conjugate_type,
                 "scored": a.conjugate_type != "oligo"} for a in paper.antibodies]
        ref = reference_paper(rows, abs_)
        for pr in res.protocols:
            for s in pr.steps:
                if s.applicable:
                    assert s.passes["main"] == ref[pr.protocol_id][s.step], (paper, pr.protocol_id, s)
