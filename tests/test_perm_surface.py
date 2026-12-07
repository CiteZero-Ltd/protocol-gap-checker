# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Permeabilisation does not apply to a surface-only panel (kit normalize.py `_applicable`)."""

import pytest

from protocol_gap_checker.rules import Antibody, Paper, Protocol, evaluate_paper, load_rule

RULE = load_rule()


def perm_applicable(technique, targets, other_technique_targets=()):
    abs_ = [Antibody("primary", technique, target=t) for t in targets]
    abs_ += [Antibody("primary", "WB", target=t) for t in other_technique_targets]
    res = evaluate_paper(Paper("p", [Protocol("P1", technique, "cell_suspension", "cells_in_suspension")], abs_), RULE)
    return next(s for s in res.protocols[0].steps if s.step == "permeabilization").applicable


@pytest.mark.parametrize("t", ["FACS", "ICC", "IF", "IHC"])
def test_surface_only_panel_has_no_perm_step(t):
    assert not perm_applicable(t, ["CD4", "CD8a", "PD-1"])


def test_one_intracellular_target_keeps_the_step():
    assert perm_applicable("FACS", ["CD4", "FOXP3"])


def test_either_or_unclear_keeps_the_step():
    assert perm_applicable("FACS", ["CD4", "CD68"])
    assert perm_applicable("FACS", ["CD4", "XYZ123"])


def test_no_primaries_keeps_the_step():
    assert perm_applicable("FACS", [])


def test_falls_back_to_all_reagents_when_none_names_the_technique():
    # as the kit: `mine or abs_`
    assert not perm_applicable("FACS", [], other_technique_targets=["CD4"])
