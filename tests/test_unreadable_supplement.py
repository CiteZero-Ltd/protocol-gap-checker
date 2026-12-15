"""One unreadable supplement is skipped with a note; the paper is still read (15 Dec 2026)."""
from pathlib import Path

from protocol_gap_checker.ingest.document import load, load_bytes

ARTICLE = Path(__file__).parent / "fixtures" / "xml" / "synthetic_article.xml"
# A macOS "._" AppleDouble file named like a PDF: what stopped PMC9870903 in the unseen-30 run.
NOT_A_PDF = b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        " + b"\x00" * 64


def test_bad_pdf_supplement_is_skipped_with_a_note(tmp_path):
    bad = tmp_path / "paper_supp5.pdf"
    bad.write_bytes(NOT_A_PDF)
    good = tmp_path / "paper_supp1.txt"
    good.write_text("Sections were blocked in 5% BSA for 1 h at room temperature.", encoding="utf-8")
    doc = load(ARTICLE, [bad, good])
    names = [p.source for p in doc.parts if p.kind == "supplement"]
    assert names == ["paper_supp1.txt"]
    assert any("paper_supp5.pdf could not be read and was skipped" in n for n in doc.notes)
    assert "5% BSA" in doc.text


def test_bad_supplement_in_memory_is_skipped_with_a_note():
    data = ARTICLE.read_bytes()
    doc = load_bytes("synthetic_article.xml", data, [("supp.pdf", NOT_A_PDF), ("supp.txt", "\xff\xfe".encode("latin-1"))])
    assert not [p for p in doc.parts if p.kind == "supplement"]
    assert sum("could not be read and was skipped" in n for n in doc.notes) == 2
    assert doc.parts  # the article itself is still there
