# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The evidence check. Example text is written for these tests, not taken from a paper."""

from protocol_gap_checker.verify import SourceText, find_rrids

TEXT = (
    "Membranes were blocked in 5% non-fat milk in TBST for 1 h at room\n"
    "temperature and incubated overnight at 4 °C with anti-Example (Acme, ab00001, 1:1000;\n"
    "RRID: AB_1234567). Signal was developed with ECL."
)
src = SourceText(TEXT)


def test_exact_quote_passes_and_maps_to_original_offsets():
    q = "Signal was developed with ECL."
    c = src.check(q)
    assert c.verified and TEXT[c.start:c.end] == q


def test_line_breaks_and_nbsp_are_collapsed():
    c = src.check("blocked in 5% non-fat milk in TBST for 1 h at room temperature")
    assert c.verified
    assert src.check("ab00001, 1:1000;").verified


def test_paraphrase_fails():
    assert src.check("Membranes were blocked with 5% milk in TBST.").reason == "quote_not_in_text"


def test_stitched_quote_fails():
    assert not src.check("blocked in 5% non-fat milk. Signal was developed with ECL.").verified


def test_case_and_symbol_changes_fail():
    assert not src.check("signal was developed with ECL.").verified
    assert not src.check("overnight at 4 oC").verified


def test_empty_quote_fails():
    assert src.check("").reason == "empty_quote"
    assert src.check(None).reason == "empty_quote"


def test_rrids_only_from_text():
    assert find_rrids(TEXT) == ["AB_1234567"]
    assert find_rrids("AB_12 and AB_123456789 are not RRIDs") == []


def test_catalogue_verbatim():
    assert src.contains_verbatim("ab00001")
    assert not src.contains_verbatim("ab0001")
