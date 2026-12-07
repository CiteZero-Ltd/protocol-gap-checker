# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A stain buffer naming a protein counts as blocking described (Rami's ruling D5; ruling 26)."""

from protocol_gap_checker.assemble import Assembler
from protocol_gap_checker.ingest.document import Document, Part
from protocol_gap_checker.reader.schema import STEPS

ANCHOR = "Cells were analysed by flow cytometry."
SB = "Cells were stained in PBS containing 2% FBS for 30 min on ice."
BLOCK = "Cells were blocked with 5% BSA for 15 min."
DOC = Document([Part("methods", "Methods", f"{ANCHOR} {SB} {BLOCK}", "probe")], "text")


def app(stain_buffer, blocking=None):
    a = {"app": "FACS", "anchor_sentence": ANCHOR,
         "sample": {"prep_type": {"value": None, "raw": None, "source_sentence": None}},
         "outsourced": {"stated": False}, "variants": [], "stain_buffer": stain_buffer}
    for s in STEPS:
        a[s] = {"stated": False, "entries": []}
    if blocking:
        a["blocking"] = {"stated": True, "entries": [blocking]}
    return a


def blocking_of(stain_buffer, blocking=None):
    asm = Assembler(DOC, [])
    return asm.protocols({"applications": [app(stain_buffer, blocking)]})[0]["steps"]["blocking"]


def test_protein_buffer_gives_blocking_named_only():
    b = blocking_of({"stated": True, "composition": "PBS containing 2% FBS", "source_sentence": SB})
    assert b["outcome"] == 1 and b["provenance"] == "stain_buffer"
    assert b["entries"][0]["evidence"][0]["verified"]


def test_buffer_named_without_composition_does_not_count():
    b = blocking_of({"stated": False, "named_only": True, "raw": "FACS buffer"})
    assert b["outcome"] == 0


def test_unverified_sentence_does_not_count():
    b = blocking_of({"stated": True, "composition": "PBS + BSA", "source_sentence": "Not in the text."})
    assert b["outcome"] == 0


def test_a_stated_blocking_step_is_left_alone():
    e = {"raw": "5% BSA 15 min", "source_sentence": BLOCK, "agent": "bsa", "percent": 5.0, "time_min": 15.0,
         "alternatives": [], "as_above": False}
    b = blocking_of({"stated": True, "composition": "PBS containing 2% FBS", "source_sentence": SB}, e)
    assert b["outcome"] == 2 and b["provenance"] == "stated"
