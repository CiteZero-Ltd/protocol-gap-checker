# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The rule of 2026-12-07: only what differs from the rule of 2026-09-29 (tests/test_rules.py).

All papers here are synthetic and exist only inside these tests.
"""

from protocol_gap_checker.rules import Antibody, Paper, Protocol, evaluate_paper, load_rule

RULE = load_rule()
ALL2 = {s: 2 for s in RULE.steps}


def run(technique, outcomes, antibodies=(), prep=None, sample=None):
    paper = Paper("P", [Protocol("p1", technique, prep, sample, dict(outcomes))], list(antibodies))
    res = evaluate_paper(paper, RULE)
    return res, {s.step: s for s in res.protocols[0].steps}


def test_default_rule_is_2026_12_07():
    assert RULE.rule_id == "completeness-2026-12-07"


def test_recorded_secondary_makes_secondary_essential_for_every_technique():
    # A-0136 item 1, condition 1: a conjugated primary alone does not, a recorded secondary does.
    for t in ("WB", "IHC", "IF", "ICC", "FACS"):
        prep = "ffpe" if t in ("IHC", "IF") else None
        _, alone = run(t, ALL2, [Antibody("primary", t, "fluorochrome")], prep=prep)
        _, with_sec = run(t, ALL2, [Antibody("primary", t, "fluorochrome"), Antibody("secondary", t, None)],
                          prep=prep)
        assert not alone["secondary_incubation"].essential
        assert with_sec["secondary_incubation"].essential, t


def test_other_conjugate_does_not_trigger_condition_2():
    # A-0136 item 2, point 3
    _, s = run("WB", ALL2, [Antibody("primary", "WB", "other")])
    assert not s["secondary_incubation"].essential
