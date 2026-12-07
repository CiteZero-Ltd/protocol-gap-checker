# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""'As described above' is credited only from a protocol of the same method (A-0107 item 1)."""

from protocol_gap_checker.assemble import Assembler
from protocol_gap_checker.ingest.document import Document, Part

EARLIER = "For immunohistochemistry, sections were blocked with 5% goat serum for 1 h."
AS_ABOVE = "Cells were blocked as described above."
DOC = Document([Part("methods", "Methods", f"{EARLIER} {AS_ABOVE}", "probe")], "text")


def entry(**fields):
    base = {k: None for k in ("agent", "percent", "time_min", "temp_c", "temp_on_ice", "ph", "method",
                              "buffer", "device", "serum_host", "repeats", "stage", "value", "section_um")}
    base.update(raw="5% goat serum 1 h", source_sentence=AS_ABOVE, alternatives=[], as_above=True,
                as_above_source_sentence=EARLIER, stated_not_done=False, withheld=False,
                agent="normal_serum", percent=5.0, time_min=60.0)
    base.update(fields)
    return base


def blocking(technique, **fields):
    asm = Assembler(DOC, [])
    r = asm.step_result("blocking", {"stated": True, "entries": [entry(**fields)]}, "P1", technique)
    return r, asm.dropped


def test_same_method_is_credited_as_inherited():
    r, dropped = blocking("IHC", as_above_app="IHC")
    assert r["outcome"] == 2 and r["provenance"] == "inherited" and not dropped


def test_other_method_counts_as_nothing():
    r, dropped = blocking("IF", as_above_app="IHC")
    assert r["outcome"] == 0
    assert dropped[0]["reason"] == "as_above_not_same_method"


def test_method_not_named_counts_as_nothing():
    r, _ = blocking("IF", as_above_app=None)
    assert r["outcome"] == 0


def test_plain_entry_unaffected():
    r, dropped = blocking("IF", as_above=False, as_above_source_sentence=None, source_sentence=EARLIER)
    assert r["outcome"] == 2 and r["provenance"] == "stated" and not dropped
