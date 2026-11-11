# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""PDF -> Methods text.

Two interchangeable backends extract WORDS with their positions; everything after that
(columns, lines, running headers, hyphenation, finding the Methods) is this module's own
code and is the same for both, so the backends can be compared fairly and swapped
without touching anything else.

- `pdfplumber` (MIT licence): installed with `pip install "protocol-gap-checker[pdf]"`.
- `pymupdf` (AGPL licence, commercial licences sold by Artifex): installed with
  `pip install "protocol-gap-checker[pymupdf]"`.

Choose with the `backend` argument or the GAPCHECK_PDF_BACKEND environment variable.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .document import Document, Part

DEFAULT_BACKEND = "pdfplumber"
_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"}


@dataclass
class Word:
    x0: float
    x1: float
    top: float
    bottom: float
    text: str


# --- backends: page -> words ------------------------------------------------------

def _words_pdfplumber(path) -> list[tuple[float, list[Word]]]:
    import pdfplumber

    pages = []
    if isinstance(path, (bytes, bytearray)):
        import io
        path = io.BytesIO(path)
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            ws = page.extract_words(x_tolerance=1, keep_blank_chars=False, use_text_flow=False)
            pages.append((float(page.width),
                          [Word(w["x0"], w["x1"], w["top"], w["bottom"], w["text"]) for w in ws]))
    return pages


def _words_pymupdf(path) -> list[tuple[float, list[Word]]]:
    import pymupdf

    pages = []
    opened = pymupdf.open(stream=bytes(path), filetype="pdf") if isinstance(path, (bytes, bytearray)) \
        else pymupdf.open(path)
    with opened as pdf:
        for page in pdf:
            ws = page.get_text("words")  # (x0, y0, x1, y1, word, block, line, word_no)
            pages.append((float(page.rect.width), [Word(w[0], w[2], w[1], w[3], w[4]) for w in ws]))
    return pages


BACKENDS = {"pdfplumber": _words_pdfplumber, "pymupdf": _words_pymupdf}


# --- shared layout code -----------------------------------------------------------

def _lines(words: list[Word]) -> list[list[Word]]:
    """Group words into lines by vertical position, then order each line left to right."""
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (round(w.top), w.x0)):
        if lines and abs(lines[-1][0].top - w.top) <= 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in lines]


def _drop_vertical(words: list[Word]) -> list[Word]:
    """Drop rotated text, such as the 'Author Manuscript' watermark NIH prints down the
    margin of author manuscripts: words much taller than the page's typical line."""
    heights = sorted(w.bottom - w.top for w in words)
    typical = heights[len(heights) // 2] or 1.0
    return [w for w in words if (w.bottom - w.top) <= 2.5 * typical
            or (w.x1 - w.x0) >= (w.bottom - w.top)]


def _page_lines(width: float, words: list[Word]) -> list[str]:
    """Reading order for one page: left column, then right column, when the page has two."""
    if not words:
        return []
    words = _drop_vertical(words)
    mid = width / 2
    spanning = [w for w in words if w.x0 < mid - 4 and w.x1 > mid + 4]
    left = [w for w in words if w.x1 <= mid + 4]
    right = [w for w in words if w.x0 >= mid - 4]
    two_col = len(spanning) < 0.04 * len(words) and len(left) > 30 and len(right) > 30
    if not two_col:
        groups = [_lines(words)]
    else:
        # Full-width lines (titles, wide tables) stay in the left stream by position.
        groups = [_lines(left + spanning), _lines([w for w in right if w not in spanning])]
    out = []
    for g in groups:
        for line in g:
            out.append(" ".join(w.text for w in line))
    return out


def _strip_running_lines(pages: list[list[str]]) -> list[list[str]]:
    """Remove running headers/footers: short lines repeated near the top or bottom of
    many pages (page numbers folded to #)."""
    if len(pages) < 3:
        return pages
    key = lambda s: re.sub(r"\d+", "#", s.strip().lower())  # noqa: E731
    edge = Counter()
    for lines in pages:
        for s in set(lines[:3] + lines[-3:]):
            edge[key(s)] += 1
    threshold = max(3, int(0.4 * len(pages)))
    running = {k for k, n in edge.items() if n >= threshold and len(k) < 120}
    cleaned = []
    for lines in pages:
        keep = []
        for i, s in enumerate(lines):
            at_edge = i < 3 or i >= len(lines) - 3
            if at_edge and (key(s) in running or re.fullmatch(r"#?\s*#\s*", key(s))):
                continue
            keep.append(s)
        cleaned.append(keep)
    return cleaned


_HYPH = re.compile(r"([\w#]+)([-\u2013])\n(\w+)")


def _join_lines(lines: list[str]) -> str:
    """Join lines into running text, repairing words and numbers broken at a line end.

    For "a-" at a line end followed by "b":
    - digits on either side, or an en dash ("#11-000-" / "003"): joined, dash kept;
    - the hyphenated form occurs elsewhere in the document: hyphen kept;
    - the joined word occurs elsewhere (any case): joined without the hyphen;
    - otherwise both parts of four or more letters ("full-" / "length"): hyphen kept,
      as a compound; shorter fragments ("Col-" / "lection"): joined.
    """
    raw = "\n".join(lines)
    for lig, rep in _LIGATURES.items():
        raw = raw.replace(lig, rep)
    flat = raw.replace("-\n", "\x00").replace("\n", " ")
    words = Counter(w.lower() for w in re.findall(r"[\w-]+", flat))

    def fix(m: re.Match) -> str:
        a, dash, b = m.group(1), m.group(2), m.group(3)
        if dash == "\u2013" or a[-1].isdigit() or b[0].isdigit() or not b[0].islower():
            return f"{a}{dash}{b}"
        if words.get(f"{a}-{b}".lower()):
            return f"{a}-{b}"
        if words.get(f"{a}{b}".lower()):
            return f"{a}{b}"
        if len(a) >= 4 and len(b) >= 4 and a.isalpha():
            return f"{a}-{b}"
        return f"{a}{b}"

    text = _HYPH.sub(fix, raw)
    return text.replace("\n", " ")


# --- finding the Methods ----------------------------------------------------------

_START = re.compile(
    r"^\s*(\d+\.?\s*)?(online\s+|star\s+)?(materials?\s+(and|&)\s+)?methods?(\s+details)?\s*$"
    r"|^\s*(\d+\.?\s*)?experimental\s+(procedures|section)\s*$",
    re.I,
)
_END = re.compile(  # a whole line, so "Results were analysed..." does not end the Methods
    r"^\s*(\d+\.?\s*)?(results|discussion|introduction|conclusions?"
    r"|references( and notes)?|acknowledge?ments?|author contributions?"
    r"|competing interests?|conflicts? of interest|funding|extended data( figures?)?"
    r"|supplementary (information|materials?)|online content|reporting summary)\s*:?\s*$",
    re.I,
)


def _methods_span(lines: list[str]) -> tuple[int, int] | None:
    """Longest run from a Methods heading line to the next end heading."""
    best = None
    for i, s in enumerate(lines):
        if not _START.match(s):
            continue
        j = i + 1
        while j < len(lines) and not _END.match(lines[j]):
            j += 1
        size = sum(len(x) for x in lines[i + 1:j])
        if best is None or size > best[2]:
            best = (i, j, size)
    if best is None or best[2] < 500:
        return None
    return best[0], best[1]


def read_pdf(path: str | Path | bytes, backend: str | None = None, name: str | None = None) -> Document:
    """path may be the file's bytes (the web page reads uploads in memory, never to disk)."""
    in_memory = isinstance(path, (bytes, bytearray))
    p = path if in_memory else Path(path)
    fname = (name or "upload.pdf") if in_memory else p.name
    name = backend or os.environ.get("GAPCHECK_PDF_BACKEND") or DEFAULT_BACKEND
    if name not in BACKENDS:
        raise ValueError(f"unknown PDF backend {name!r}; choose from {sorted(BACKENDS)}")
    try:
        pages = BACKENDS[name](p)
    except ImportError as e:
        extra = "pdf" if name == "pdfplumber" else "pymupdf"
        raise ImportError(f'PDF support needs: pip install "protocol-gap-checker[{extra}]"') from e

    page_lines = _strip_running_lines([_page_lines(w, ws) for w, ws in pages])
    lines = [s for page in page_lines for s in page]
    notes = [
        f"Read from PDF with the {name} backend; layout errors are possible.",
        "PDF fonts can store symbols wrongly (for example \u00b5 read as m, so '1 \u00b5g/mL' "
        "becomes '1 mg/mL'; \u00b0 dropped; + read as \u00fe). Check any value with a unit "
        "against the paper, or use the PMC XML where there is one.",
    ]
    span = _methods_span(lines)
    if span is None:
        notes.append("No Methods heading was found in the PDF; the whole text was read.")
        body, title = _join_lines(lines), "Full text (no Methods heading found)"
    else:
        i, j = span
        body, title = _join_lines(lines[i + 1:j]), lines[i].strip()
    if not body.strip():
        notes.append("The PDF has no extractable text (it may be a scan); nothing was read.")
    return Document([Part("methods", title, body, fname)], "pdf", notes=notes)
