# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The text the model reads, and the only text quotes are checked against.

Every input route (PMC XML, PDF, plain text, supplement files) ends as one Document. The
model is shown exactly `Document.text`, so a verified quote is a quote from what the
model saw, which is a faithful extract of the user's file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# Refuse rather than truncate: a silently shortened Methods text would turn reported
# steps into possible gaps.
MAX_CHARS = 400_000


@dataclass
class Part:
    kind: str  # methods | table | supplement | text
    title: str
    text: str
    source: str  # file name it came from


@dataclass
class Document:
    parts: list[Part]
    source_kind: str  # pmc_xml | pdf | text
    supplements_referenced: list[str] = field(default_factory=list)  # labels/captions in the article
    notes: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        blocks = []
        for p in self.parts:
            heading = f"## {p.title}" if p.title else "##"
            blocks.append(f"{heading}\n{p.text.strip()}")
        return "\n\n".join(blocks) + "\n"

    def check_size(self) -> None:
        n = len(self.text)
        if n > MAX_CHARS:
            raise ValueError(
                f"The input is {n:,} characters, above the {MAX_CHARS:,} limit. Pass only the "
                "Methods and the supplementary file(s) that describe methods, not data tables."
            )


def _supplement_text(name: str, data: bytes) -> str:
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        from .pdf import read_pdf
        return "\n\n".join(x.text for x in read_pdf(data, name=name).parts)
    if suffix == ".docx":
        from .docx import docx_text
        return docx_text(data)
    return _decode_text(data, name)


def _add_supplement(doc: Document, name: str, get_bytes) -> None:
    """Add one supplement. A file that cannot be read (damaged, mislabelled, wrong encoding) is
    skipped with a note, so the rest of the paper is still checked (15 Dec 2026)."""
    try:
        body = _supplement_text(name, get_bytes())
    except Exception as e:  # noqa: BLE001 - any reader failure means this one file is unusable
        reason = str(e).strip().splitlines()[0][:160] if str(e).strip() else type(e).__name__
        doc.notes.append(f"Supplementary file {name} could not be read and was skipped ({reason}). "
                         "Steps described only there will show as possible gaps.")
        return
    doc.parts.append(Part("supplement", f"Supplement: {name}", body, name))


def load(path: str | Path, supplements: list[str | Path] = ()) -> Document:
    """Read an article file (.xml/.nxml PMC, .pdf, or plain text) plus optional supplements."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in (".xml", ".nxml"):
        from .pmc_xml import read_pmc_xml
        doc = read_pmc_xml(p)
    elif suffix == ".pdf":
        from .pdf import read_pdf  # noqa: F401  (added with the PDF route)
        doc = read_pdf(p)
    else:
        doc = Document([Part("text", "", p.read_text(encoding="utf-8"), p.name)], "text")
    for s in supplements:
        sp = Path(s)
        _add_supplement(doc, sp.name, lambda sp=sp: sp.read_bytes())
    if doc.supplements_referenced and not supplements:
        doc.notes.append(
            "The article refers to supplementary material that was not supplied: "
            + "; ".join(doc.supplements_referenced)
            + ". Steps described there will show as possible gaps."
        )
    doc.check_size()
    return doc


def _decode_text(data: bytes, name: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ValueError(f"{name}: plain text must be UTF-8") from e


def load_bytes(name: str, data: bytes, supplements: list[tuple[str, bytes]] = ()) -> Document:
    """As load(), from uploaded bytes held in memory. Nothing is written to disk."""
    suffix = Path(name).suffix.lower()
    if suffix in (".xml", ".nxml"):
        from .pmc_xml import read_pmc_xml
        doc = read_pmc_xml(data, name=name)
    elif suffix == ".pdf":
        from .pdf import read_pdf
        doc = read_pdf(data, name=name)
    else:
        doc = Document([Part("text", "", _decode_text(data, name), name)], "text")
    for sname, sdata in supplements:
        _add_supplement(doc, sname, lambda sdata=sdata: sdata)
    if doc.supplements_referenced and not supplements:
        doc.notes.append(
            "The article refers to supplementary material that was not supplied: "
            + "; ".join(doc.supplements_referenced)
            + ". Steps described there will show as possible gaps."
        )
    doc.check_size()
    return doc
