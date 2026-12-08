# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PMC (JATS) article XML -> the Methods sections and antibody tables, as text.

What is kept:
- every top-level section that is a Methods section, found by `sec-type` containing
  "method" or by a title such as "Methods", "Materials and Methods", "Experimental
  procedures", "Online methods", "STAR Methods" (journals use all of these, and some
  give no sec-type at all), with all its subsections;
- every table anywhere in the article whose caption or header mentions antibodies or
  key resources, flattened to one line per row;
- the labels and captions of supplementary files the article refers to, so the result
  can say which supplements were not supplied.

What is not kept: Introduction, Results, Discussion, figure legends, references. The v15
method allows a figure legend to supply a condition once the Methods establish the
technique; v0.1 leaves legends out and says so in the README.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import defusedxml.ElementTree as SafeET
from pathlib import Path

from .document import Document, Part

_METHODS_TITLE = re.compile(
    r"^\s*(online\s+|star\s*[★*]?\s*|supplementary\s+)?(materials?\s+(and|&)\s+)?methods?\b"
    r"|^\s*experimental\s+(procedures|section|methods)\b"
    r"|^\s*methods?\s+(and|&)\s+materials?\b",
    re.I,
)
_TABLE_WANTED = re.compile(r"antibod|key\s+resources|reagents?\s+table", re.I)
# Figure legends are read for antibodies only (methods-extract-v3): a legend that names a staining
# technique or an antibody. Legends never create a protocol or supply a step (assemble.py).
_LEGEND_WANTED = re.compile(
    r"antibod|\banti-|western|immunoblot|\bblot|flow\s+cytometr|\bFACS\b|immunofluoresc|"
    r"immunohisto|immunocyto|immunostain|immunolabel", re.I)
_LEGEND_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")
_WS = re.compile(r"\s+")
# Removed from inside a paragraph: footnote bodies would break sentences apart, and
# tables and figures are handled separately.
_DROP_IN_PARAGRAPH = {"fn", "table-wrap-foot", "table-wrap", "fig"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el: ET.Element) -> str:
    return _WS.sub(" ", "".join(el.itertext())).strip()


def _remove_keep_tail(parent: ET.Element, child: ET.Element) -> None:
    """Remove child but keep the text that follows it (ElementTree stores it on child.tail)."""
    tail = child.tail or ""
    kids = list(parent)
    i = kids.index(child)
    if i > 0:
        kids[i - 1].tail = (kids[i - 1].tail or "") + tail
    else:
        parent.text = (parent.text or "") + tail
    parent.remove(child)


def _title(sec: ET.Element) -> str:
    t = next((c for c in sec if _local(c.tag) == "title"), None)
    return _text(t) if t is not None else ""


def _is_methods(sec: ET.Element) -> bool:
    st = (sec.get("sec-type") or "").lower()
    return "method" in st or bool(_METHODS_TITLE.search(_title(sec)))


def _table_lines(tw: ET.Element) -> list[str]:
    lines = []
    for row in tw.iter():
        if _local(row.tag) != "tr":
            continue
        cells = [_text(c) for c in row if _local(c.tag) in ("td", "th")]
        if any(cells):
            lines.append(" | ".join(cells))
    return lines


def _caption(tw: ET.Element) -> str:
    bits = []
    for c in tw:
        if _local(c.tag) in ("label", "caption"):
            bits.append(_text(c))
    return " ".join(b for b in bits if b)


def _section_blocks(sec: ET.Element, path: list[str], out: list[tuple[str, list[str]]]) -> None:
    """Depth-first: one block per section holding its own paragraphs (not its children's)."""
    here = path + ([_title(sec)] if _title(sec) else [])
    paras = []
    for child in sec:
        tag = _local(child.tag)
        if tag == "p":
            # Drop nested table-wraps/figures inside a paragraph; tables are handled below.
            for nested in list(child):
                if _local(nested.tag) in _DROP_IN_PARAGRAPH:
                    _remove_keep_tail(child, nested)
            t = _text(child)
            if t:
                paras.append(t)
        elif tag in ("list",):
            for item in child.iter():
                if _local(item.tag) == "list-item":
                    t = _text(item)
                    if t:
                        paras.append(t)
    if paras:
        out.append((" / ".join(here), paras))
    for child in sec:
        if _local(child.tag) == "sec":
            _section_blocks(child, here, out)


def read_pmc_xml(path: str | Path | bytes, name: str | None = None) -> Document:
    """path may be the file's bytes (the web page reads uploads in memory, never to disk)."""
    if isinstance(path, (bytes, bytearray)):
        import io
        src, fname = io.BytesIO(path), name or "upload.xml"
    else:
        src = Path(path)
        fname = src.name
    # defusedxml refuses entity expansion and external references: user files reach a server.
    root = SafeET.parse(src).getroot()
    body = next((e for e in root.iter() if _local(e.tag) == "body"), None)
    back = next((e for e in root.iter() if _local(e.tag) == "back"), None)

    parts: list[Part] = []
    methods_secs = []
    for container in (body, back):
        if container is None:
            continue
        for sec in container:
            if _local(sec.tag) == "sec" and _is_methods(sec):
                methods_secs.append(sec)

    # Tables are collected before sections are flattened (flattening removes nested ones).
    tables = []
    for tw in root.iter():
        if _local(tw.tag) != "table-wrap":
            continue
        cap = _caption(tw)
        rows = _table_lines(tw)
        header = rows[0] if rows else ""
        if _TABLE_WANTED.search(cap) or _TABLE_WANTED.search(header):
            tables.append(Part("table", f"Table: {cap}" if cap else "Table", "\n".join(rows), fname))

    for sec in methods_secs:
        blocks: list[tuple[str, list[str]]] = []
        _section_blocks(sec, [], blocks)
        for title, paras in blocks:
            parts.append(Part("methods", title, "\n".join(paras), fname))

    parts.extend(tables)

    legends = []
    for fig in root.iter():
        if _local(fig.tag) != "fig":
            continue
        label = next((_text(c) for c in fig if _local(c.tag) == "label"), "")
        cap = _WS.sub(" ", next((_text(c) for c in fig if _local(c.tag) == "caption"), "")).strip()
        keep = [x for x in _LEGEND_SENTENCE.split(cap) if _LEGEND_WANTED.search(x)]
        if keep:  # only the sentences that name an antibody or a staining readout
            legends.append(" ".join(([label.strip()] if label.strip() else []) + keep))
    if legends:
        parts.append(Part("legend", "Figure legends", "\n".join(legends), fname))

    supps = []
    for sm in root.iter():
        if _local(sm.tag) != "supplementary-material":
            continue
        label = _caption(sm)
        href = None
        for el in sm.iter():
            for k, v in el.attrib.items():
                if k.endswith("href"):
                    href = v
        supps.append(" ".join(x for x in (label, f"({href})" if href else "") if x) or "unnamed file")

    doc = Document(parts, "pmc_xml", supplements_referenced=supps)
    if not methods_secs:
        doc.notes.append("No Methods section was found in the XML; nothing was read from the article body.")
    return doc
