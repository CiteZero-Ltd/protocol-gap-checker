# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The ten accepted forms of A-0105 item 5, through the kit's own parser (rules/dilution.py)."""

import pytest

from protocol_gap_checker.rules import dilution as D

COUNTED = ["1:200", "1:250-1:1000", "2 µg/mL", "1-5 µg/ml", "0.8 (mg/ml)", "5 µl per test",
           "0.2 µg per test", "0.25 µg per million cells", "60 nM", "ready-to-use"]
NOT_COUNTED = ["used at optimal concentrations", "1:000", "as recommended", ""]


@pytest.mark.parametrize("raw", COUNTED)
def test_counted(raw):
    assert D.dilution_specified({"stated": True, **D.to_dilution(raw)})


@pytest.mark.parametrize("raw", NOT_COUNTED)
def test_not_counted(raw):
    assert not D.dilution_specified({"stated": True, **D.to_dilution(raw)})


def test_one_field_per_form():
    assert len({next(k for k, v in D.to_dilution(r).items() if v is not None) for r in COUNTED}) == 10
    assert len(D._DIL_SPECIFIED) == 10
