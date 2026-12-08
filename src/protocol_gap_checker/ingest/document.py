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
    kind: str  # methods | table | legend | supplement | text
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

    def spans(self, kind: str) -> list[tuple[int, int]]:
        """Character spans in `text` of the parts of one kind (heading included)."""
        out, pos = [], 0
        for p in self.parts:
            heading = f"## {p.title}" if p.title else "##"
            block = f"{heading}\n{p.text.strip()}"
            if p.kind == kind:
                out.append((pos, pos + len(block)))
            pos += len(block) + 2
        return out

    def check_size(self) -> None:
        n = len(self.text)
        if n > MAX_CHARS:
            raise ValueError(
                f"The input is {n:,} characters, above the {MAX_CHARS:,} limit. Pass only the "
                "Methods and the supplementary file(s) that describe methods, not data tables."
            )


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
        if sp.suffix.lower() == ".pdf":
            from .pdf import read_pdf
            sub = read_pdf(sp)
            body = "\n\n".join(x.text for x in sub.parts)
        elif sp.suffix.lower() == ".docx":
            from .docx import docx_text
            body = docx_text(sp.read_bytes())
        else:
            body = sp.read_text(encoding="utf-8")
        doc.parts.append(Part("supplement", f"Supplement: {sp.name}", body, sp.name))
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
        if Path(sname).suffix.lower() == ".pdf":
            from .pdf import read_pdf
            body = "\n\n".join(x.text for x in read_pdf(sdata, name=sname).parts)
        elif Path(sname).suffix.lower() == ".docx":
            from .docx import docx_text
            body = docx_text(sdata)
        else:
            body = _decode_text(sdata, sname)
        doc.parts.append(Part("supplement", f"Supplement: {sname}", body, sname))
    if doc.supplements_referenced and not supplements:
        doc.notes.append(
            "The article refers to supplementary material that was not supplied: "
            + "; ".join(doc.supplements_referenced)
            + ". Steps described there will show as possible gaps."
        )
    doc.check_size()
    return doc
