# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A free screen of supplementary files: is this file worth sending to the model?

No model call, nothing sent anywhere: the file's text is read on this machine and searched for
antibody-staining vocabulary. Each file gets one of three verdicts, with the counts behind it
and, where there is one, a verbatim sentence as evidence:

  read    it names antibodies or immunostaining AND describes at least 3 kinds of staining step
          or reagent detail (dilution, blocking, incubation, fixation, ...)
  skip    no staining detail at all (antibodies named only in figure legends, say); or one kind
          of step word and no reagent detail (identifiers, supplier, dilution, primary/secondary);
          or no antibody word and at most 1 kind; or a file type the checker cannot read; or no
          text could be taken from it
  unsure  everything in between: the user decides

First thresholds fixed 7 December 2026, before the screen was run on any paper. Tightened
8 December 2026 on half of a set of files labelled by hand, then tested once on the other half
(03_gap_checker/SCREEN_TUNING_PLAN_2026-12-07.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

READABLE = {".pdf", ".docx", ".txt", ".text", ".md"}

ANTIBODY = re.compile(
    r"\bantibod(?:y|ies)\b|\bIgG\d?\b|\bimmuno(?:histochem|fluoresc|cytochem|blot|stain|label)\w*"
    r"|\bwestern\s+blot\w*|\bflow\s+cytometr\w*|\bFACS\b|\bRRID\b", re.I)

STEP_KINDS = {
    "dilution": re.compile(r"\b1\s*[:/]\s*\d{2,5}\b|\bdilut\w*", re.I),
    "primary/secondary": re.compile(r"\b(?:primary|secondary)\s+antibod", re.I),
    "blocking": re.compile(r"\bblock(?:ing|ed)\b", re.I),
    "incubation": re.compile(r"\bincubat\w*", re.I),
    "fixation": re.compile(r"\bfix(?:ed|ation)\b|\bparaformaldehyde\b|\bPFA\b|\bformalin\b", re.I),
    "antigen retrieval": re.compile(r"\bantigen\s+retrieval\b|\bcitrate\s+buffer\b|\bheat-induced\b", re.I),
    "permeabilisation": re.compile(r"\bpermeabili[sz]\w*|\bTriton\b|\bsaponin\b", re.I),
    "identifiers": re.compile(r"\bcat(?:alog(?:ue)?)?\.?\s*(?:no\b|#|number\b)|\bclone\b|\bRRID\b|\bab\d{4,6}\b", re.I),
    "supplier": re.compile(
        r"\b(?:abcam|cell\s+signal(?:l)?ing|CST|biolegend|invitrogen|thermo\s*fisher|santa\s+cruz|"
        r"BD\s+(?:biosciences|pharmingen)|proteintech|millipore|merck|sigma(?:-aldrich)?|R&D\s+systems|ebioscience|"
        r"jackson\s+immuno\w*|dako|agilent|novus|bethyl|miltenyi|leica|vector\s+laboratories|abclonal|biotechne|genetex)\b",
        re.I),
    "washes": re.compile(r"\bwash(?:ed|es|ing)\b", re.I),
}
READ_MIN_KINDS = 3
SKIP_MAX_KINDS = 1
REAGENT_KINDS = {"identifiers", "supplier", "dilution", "primary/secondary"}
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")


@dataclass
class Screen:
    name: str
    verdict: str  # read | skip | unsure
    reason: str
    antibody_mentions: int = 0
    step_kinds: list[str] = field(default_factory=list)
    chars: int = 0
    example: str | None = None  # verbatim sentence from the file

    def as_dict(self) -> dict:
        return {"file": self.name, "verdict": self.verdict, "reason": self.reason,
                "antibody_mentions": self.antibody_mentions, "step_kinds": self.step_kinds,
                "chars": self.chars, "example": self.example}


def _text_of(name: str, data: bytes) -> str:
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        from .pdf import read_pdf
        return "\n\n".join(p.text for p in read_pdf(data, name=name).parts)
    if suffix == ".docx":
        from .docx import docx_text
        return docx_text(data)
    return data.decode("utf-8-sig", errors="replace")


def _example(text: str) -> str | None:
    best, score = None, 0
    for s in _SENT.split(text):
        s = " ".join(s.split())
        if not 20 <= len(s) <= 400 or not ANTIBODY.search(s):
            continue
        k = sum(1 for rx in STEP_KINDS.values() if rx.search(s))
        if k > score:
            best, score = s, k
    return best


def screen_text(name: str, text: str) -> Screen:
    ab = len(ANTIBODY.findall(text))
    kinds = [k for k, rx in STEP_KINDS.items() if rx.search(text)]
    n = len(text)
    counts = f"{ab} antibody/immunostaining mention(s); step details: {', '.join(kinds) or 'none'}"
    if not text.strip():
        return Screen(name, "skip", "no text could be taken from this file (scanned images?)", chars=0)
    if ab and len(kinds) >= READ_MIN_KINDS:
        return Screen(name, "read", counts, ab, kinds, n, _example(text))
    if not ab and len(kinds) <= SKIP_MAX_KINDS:
        return Screen(name, "skip", f"probably not about antibody staining: {counts}", ab, kinds, n)
    if not kinds:
        return Screen(name, "skip", f"names antibodies or immunostaining but gives no staining details "
                                    f"(figure legends?): {counts}", ab, kinds, n)
    if len(kinds) == 1 and not set(kinds) & REAGENT_KINDS:
        return Screen(name, "skip", f"one step word and no antibody reagent details: {counts}", ab, kinds, n)
    return Screen(name, "unsure", counts, ab, kinds, n, _example(text))


def screen_file(name: str, data: bytes) -> Screen:
    """Screen one supplementary file held in memory."""
    suffix = Path(name).suffix.lower()
    if suffix not in READABLE:
        return Screen(name, "skip", f"the checker cannot read {suffix or 'files without an extension'} files; "
                                    "if it holds methods, save that part as PDF, Word (.docx) or text")
    try:
        text = _text_of(name, data)
    except Exception as e:  # a damaged PDF: say so, don't stop the check
        return Screen(name, "skip", f"the file could not be read ({type(e).__name__})")
    return screen_text(name, text)
