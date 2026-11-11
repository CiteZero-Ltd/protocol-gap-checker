# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF route. The test PDF is generated here from synthetic sentences; no paper is used."""

import pytest

from protocol_gap_checker.ingest.pdf import Word, _drop_vertical, _join_lines, _methods_span, read_pdf
from protocol_gap_checker.verify import SourceText

pymupdf = pytest.importorskip("pymupdf")


# --- helpers ------------------------------------------------------------------------

def test_word_split_at_margin_is_rejoined():
    assert _join_lines(["the Col-", "lection was"]) == "the Collection was"


def test_compound_kept_when_seen_elsewhere_or_long():
    assert _join_lines(["a full-", "length clone"]) == "a full-length clone"
    assert _join_lines(["paraffin-embedded here, and paraffin-", "embedded there"]).endswith(
        "paraffin-embedded there")


def test_joined_form_seen_elsewhere_wins():
    assert _join_lines(["the antibody, the anti-", "body"]) == "the antibody, the antibody"


def test_numbers_and_en_dashes_are_joined_without_space():
    assert _join_lines(["IgG1 (#11–000–", "003; Acme)"]) == "IgG1 (#11–000–003; Acme)"
    assert _join_lines(["CD-", "45"]) == "CD-45"


def test_ligatures_are_expanded():
    assert _join_lines(["ﬁxed in PFA"]) == "fixed in PFA"


def test_vertical_watermark_words_dropped():
    body = [Word(50 + i * 30, 75 + i * 30, 100, 110, "word") for i in range(20)]
    mark = [Word(10, 20, 300, 400, "Author"), Word(10, 20, 420, 520, "Manuscript")]
    assert [w.text for w in _drop_vertical(body + mark)] == ["word"] * 20


def test_methods_span_stops_at_whole_line_headings_only():
    lines = ["Introduction", "intro text " * 20, "Materials and Methods", "x" * 300,
             "Results were analysed with care.", "y" * 300, "Results", "results text"]
    i, j = _methods_span(lines)
    assert lines[i] == "Materials and Methods" and lines[j] == "Results"


# --- generated two-column PDF, both backends ---------------------------------------

LEFT = ("Methods. Membranes were blocked in 5% milk in TBST for 1 h at room temperature. "
        "They were incubated overnight at 4 C with the primary antibody diluted 1:1000.")
RIGHT = ("Membranes were washed three times in TBST for 10 min each. "
         "Signal was developed with ECL and imaged on a camera system.")


@pytest.fixture(scope="module")
def two_column_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("pdf") / "synthetic.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(pymupdf.Rect(40, 60, 555, 90), "Introduction", fontsize=11)
    page.insert_textbox(pymupdf.Rect(40, 95, 555, 140), "Background text that is not part of the methods. " * 2,
                        fontsize=9)
    page.insert_textbox(pymupdf.Rect(40, 150, 290, 170), "Materials and Methods", fontsize=11)
    page.insert_textbox(pymupdf.Rect(40, 175, 290, 800), (LEFT + " ") * 6, fontsize=9)
    page.insert_textbox(pymupdf.Rect(305, 175, 555, 800), (RIGHT + " ") * 6, fontsize=9)
    doc.save(path)
    return path


@pytest.mark.parametrize("backend", ["pdfplumber", "pymupdf"])
def test_two_columns_read_in_order(two_column_pdf, backend):
    doc = read_pdf(two_column_pdf, backend=backend)
    src = SourceText(doc.text)
    assert src.check("Membranes were blocked in 5% milk in TBST for 1 h at room temperature.").verified
    assert src.check("Signal was developed with ECL and imaged on a camera system.").verified
    assert doc.text.index("blocked in 5% milk") < doc.text.index("Signal was developed")
    assert any(backend in n for n in doc.notes)


def test_unknown_backend_refused(two_column_pdf):
    with pytest.raises(ValueError, match="unknown PDF backend"):
        read_pdf(two_column_pdf, backend="nope")
