# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
from pathlib import Path

import pytest

from protocol_gap_checker.ingest import load
from protocol_gap_checker.ingest.document import MAX_CHARS
from protocol_gap_checker.verify import SourceText

FIX = Path(__file__).parent / "fixtures" / "xml" / "synthetic_article.xml"


def test_reads_methods_sections_only():
    doc = load(FIX)
    titles = [p.title for p in doc.parts if p.kind == "methods"]
    assert titles == ["Methods / Western blotting", "Methods / Immunohistochemistry"]
    assert "Background that must not be read" not in doc.text
    assert "Immunoblotting showed a band" not in doc.text  # Results excluded


def test_footnote_bodies_do_not_break_sentences():
    doc = load(FIX)
    assert "footnote text" not in doc.text
    assert SourceText(doc.text).check(
        "incubated overnight at 4 °C with anti-Example (Acme, ab00001, 1:1000)."
    ).verified


def test_antibody_table_kept_other_tables_dropped():
    doc = load(FIX)
    tables = [p for p in doc.parts if p.kind == "table"]
    assert len(tables) == 1 and "Antibodies used" in tables[0].title
    assert "Example | Acme | ab00001 | 1:1000" in tables[0].text
    assert "ACGT" not in doc.text


def test_unsupplied_supplement_is_noted():
    doc = load(FIX)
    assert doc.supplements_referenced and "supp_methods.docx" in doc.supplements_referenced[0]
    assert any("not supplied" in n for n in doc.notes)


def test_supplement_text_is_appended(tmp_path):
    s = tmp_path / "supp_methods.txt"
    s.write_text("Sections were blocked with 3% BSA for 30 min.", encoding="utf-8")
    doc = load(FIX, [s])
    assert doc.parts[-1].kind == "supplement"
    assert SourceText(doc.text).check("Sections were blocked with 3% BSA for 30 min.").verified
    assert not any("not supplied" in n for n in doc.notes)


def test_entity_expansion_is_refused(tmp_path):
    bomb = tmp_path / "bomb.xml"
    bomb.write_text('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "xx">]><article>&x;</article>')
    with pytest.raises(Exception):
        load(bomb)


def test_oversized_input_is_refused_not_truncated(tmp_path):
    big = tmp_path / "big.txt"
    big.write_text("a" * (MAX_CHARS + 1))
    with pytest.raises(ValueError, match="limit"):
        load(big)


def test_star_methods_title_with_star_sign_is_methods():
    # Cell Press XML titles the section "STAR★Methods" (U+2605), with no space
    from protocol_gap_checker.ingest.pmc_xml import _METHODS_TITLE
    for t in ("STAR★Methods", "STAR★METHODS", "STAR Methods", "STAR*Methods", "Materials and Methods"):
        assert _METHODS_TITLE.search(t), t
    assert not _METHODS_TITLE.search("Starvation methods were not used")
