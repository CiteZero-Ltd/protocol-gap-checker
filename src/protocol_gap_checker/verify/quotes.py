# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deterministic evidence checks. No model is involved here.

A quote counts as evidence only if it occurs in the user's text after runs of whitespace
are collapsed to one space on both sides. Nothing else is normalised: not case, not
typos, not hyphenation, not µ/u or °C/oC. This is the same rule the frozen v15 method
used (`ingest.py --source`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_WS = re.compile(r"\s+")
# RRIDs for antibodies have one shape. They are taken only from the text, never from a model.
_RRID = re.compile(r"\bAB_\d{6,8}\b")


@dataclass(frozen=True)
class QuoteCheck:
    quote: str
    verified: bool
    start: int | None = None  # character offsets into the ORIGINAL text
    end: int | None = None
    reason: str | None = None


class SourceText:
    """The user's text, held in memory only, with a whitespace-collapsed index."""

    def __init__(self, text: str):
        self.text = text
        norm_chars: list[str] = []
        self._orig_index: list[int] = []  # norm position -> original position
        prev_space = True  # also strips leading whitespace
        for i, ch in enumerate(text):
            if ch.isspace():
                if not prev_space:
                    norm_chars.append(" ")
                    self._orig_index.append(i)
                prev_space = True
            else:
                norm_chars.append(ch)
                self._orig_index.append(i)
                prev_space = False
        self.normalised = "".join(norm_chars)

    @staticmethod
    def _norm(s: str) -> str:
        return _WS.sub(" ", s).strip()

    def check(self, quote: str | None) -> QuoteCheck:
        if quote is None or not self._norm(quote):
            return QuoteCheck(quote or "", False, reason="empty_quote")
        q = self._norm(quote)
        pos = self.normalised.find(q)
        if pos < 0:
            return QuoteCheck(quote, False, reason="quote_not_in_text")
        start = self._orig_index[pos]
        end = self._orig_index[pos + len(q) - 1] + 1
        return QuoteCheck(quote, True, start, end)

    def contains_verbatim(self, value: str | None) -> bool:
        """For identifiers such as catalogue numbers: present exactly as printed."""
        return bool(value) and self._norm(value) in self.normalised


def find_rrids(text: str) -> list[str]:
    """Antibody RRIDs exactly as printed, in order of first appearance, de-duplicated."""
    seen: dict[str, None] = {}
    for m in _RRID.finditer(text):
        seen.setdefault(m.group(0), None)
    return list(seen)
