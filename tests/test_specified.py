# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When a stated step is specified (2) rather than named only (1), as the audit kit decides it."""

from protocol_gap_checker.assemble import Assembler
from protocol_gap_checker.ingest.document import Document, Part

SENT = "Sections were treated overnight at 4 °C for 1 h with 5% agent three times."


def outcome(step, *entries):
    asm = Assembler(Document([Part("methods", "Methods", SENT, "t")], "text"), [])
    full = []
    for e in entries:
        base = {k: None for k in ("agent", "percent", "time_min", "temp_c", "temp_on_ice", "ph", "method",
                                  "buffer", "device", "serum_host", "repeats", "stage", "value",
                                  "section_um", "as_above_source_sentence")}
        base.update(raw="overnight at 4 °C", source_sentence=SENT, alternatives=[], as_above=False,
                    stated_not_done=False, withheld=False)
        base.update(e)
        full.append(base)
    return asm.step_result(step, {"stated": True, "entries": full}, "t")["outcome"]


def alt(time_min=None, temp_c=None):
    return {"raw": "x", "time_min": time_min, "temp_c": temp_c, "temp_on_ice": None}


def test_alternatives_need_every_branch():
    assert outcome("primary_incubation", {"alternatives": [alt(60), alt(960, 4)]}) == 2
    assert outcome("primary_incubation", {"alternatives": [alt(960, 4), alt()]}) == 1


def test_on_ice_counts_as_temperature():
    assert outcome("primary_incubation", {"temp_on_ice": True}) == 2
    assert outcome("fixation", {"temp_on_ice": True}) == 2


def test_other_alone_is_named_only():
    assert outcome("detection", {"value": "other"}) == 1
    assert outcome("detection", {"value": "proprietary"}) == 2
    assert outcome("retrieval", {"method": "other"}) == 1
    assert outcome("retrieval", {"method": "other", "ph": 6}) == 2


def test_every_entry_must_carry_a_detail():
    assert outcome("fixation", {"agent": "pfa", "percent": 4}, {}) == 1
    assert outcome("fixation", {"agent": "pfa"}, {"time_min": 10}) == 2
