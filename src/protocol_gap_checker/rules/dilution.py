# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dilution: what the paper said about how much antibody, and whether it counts.

Copied without change from the audit kit's normalize.py (frozen kit of 2026-11-30,
sha256 f3a9fb31e75112100539cb014c04c1138a34959a6191078b2ad14d2f56e81318; lines 399-403,
717-719 and 721-894), so the checker decides "counted" exactly as the paper does:
A-0105 item 5, "an amount is given in one of the ten accepted forms" (`_DIL_SPECIFIED`).
Only this header and the imports are new. The comments are the kit's own.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any


def _clean(s: Any) -> str:
    if s is None:
        return ""
    s = unicodedata.normalize("NFKD", str(s))
    return re.sub(r"\s+", " ", s).strip().lower()


_DIL_FIELDS = ("ratio", "ratio_range", "ug_ml", "ug_ml_range", "mg_ml", "ul_per_volume",
               "ug_per_test", "ug_per_1e6_cells", "molar_nm", "ready_to_use",
               "titrated_not_reported")

# Rami's ruling, 2026-09-22 (B8). 430 STATED dilutions carried no storable value, 271 in 41
# cancer papers and 159 in 30 immunology papers, and the corpus was scoring them as gaps.
# Most of them are not gaps. "RTU", "5 ul/test", "0.25 ug per million cells" and "60 nM" are
# specifications; the schema simply had two units and the literature uses six. The immunology
# dilution rate of 24.2% against cancer's 57.1% is partly this, for the same reason the
# identifier gap is partly a vocabulary difference: we were measuring how a field talks and
# calling it how a field reports.
#
# The one that stays a gap is `titrated_not_reported`. "Antibodies were used at optimal
# concentrations" tells a replicator that a titration happened and withholds its result,
# which is a different and more interesting failure than saying nothing at all, so it is
# recorded as its own countable state rather than folded into either side.
_RX_RATIO = re.compile(r"1\s*[:/]\s*(\d[\d,]*)")
_RX_UGML = re.compile(r"(\d+(?:\.\d+)?)\s*(?:µ|μ|u|micro)g\s*/\s*m?l")
_RX_UGML_RANGE = re.compile(r"(?i)(?:between\s+)?(\d+(?:\.\d+)?)\s*(?:(?:µ|μ|u|micro)g\s*/\s*m?l\s*)?"
                            r"(?:-|to|and)\s*(\d+(?:\.\d+)?)\s*(?:µ|μ|u|micro)g\s*/\s*m?l")
_RX_RTU = re.compile(r"(?i)\b(ready[- ]to[- ]use|\bRTU\b|pre-?diluted|undiluted|"
                     r"working\s+(?:solution|dilution)|neat)\b")
_RX_TITR = re.compile(r"(?i)\boptimal(?:ly)?\s+(?:concentrations?|dilutions?|titrated)|"
                      r"titrated\s+(?:in\s+house|for\s+each)|"
                      r"(?:concentrations?|dilutions?)\s+recommended\s+by\s+the\s+manufacturer|"
                      r"according\s+to\s+the\s+manufacturer'?s?\s+(?:recommendations?|instructions?)|"
                      r"manufacturer'?s?\s+recommended\s+(?:concentrations?|dilutions?)")
_RX_UL_IN = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:µ|μ|u|micro)l\b[^.]{0,40}?\bin\b\s*"
                       r"(\d+(?:\.\d+)?)\s*(?:µ|μ|u|micro)l")
_RX_UL_PER = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:µ|μ|u|micro)l\s*(?:/|per)\s*"
                        r"(test|well|sample|tube|reaction|million\s+cells|10\^?6\s*cells)")
# A-0089 section 2 item 1. An amount per test stated in MICROGRAMS had no field, so
# PMC9123179's "diluted to the working concentration of 0.2 µg per test" was counted as
# stating no dilution for all 16 of its primary antibodies. Amit ruled it a stated amount, in
# the same family as microlitres per test and micrograms per million cells, both of which
# already counted. The kit-fix note asked for `ul_per_test`, but microlitres per test already
# parse into `ul_per_volume`; the survey of unit codes found this gap instead.
#
# Both the MICRO SIGN and GREEK SMALL LETTER MU are accepted, because the corpus uses both.
# "per test" is required explicitly, so this cannot swallow µg/mL or µg per million cells.
_RX_UG_TEST = re.compile(
    r"(?i)(\d+(?:\.\d+)?)\s*(?:\u00b5g|\u03bcg|ug)\s*(?:/|per\s+)\s*test\b")
# A-0085 fix 3. A table that puts the unit in the column header leaves the cell a bare
# number, and a stated concentration read as not stated. PMC7946630 carries "0.8 (mg/ml)".
# mg/mL is a THOUSAND times µg/mL, so it gets its own field and is never coerced into ug_ml.
_RX_MGML = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*\(?\s*mg\s*/\s*m\s*l\s*\)?")
_RX_UG_CELLS = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:µ|μ|u|micro)g\s*(?:/|per)\s*"
                          r"(?:1\s*)?(?:million|10\^?6|1e6)\s*cells")
_RX_MOLAR = re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(n|µ|μ|u|micro|m|p)M\b")
_MOLAR_TO_NM = {"p": 0.001, "n": 1.0, "µ": 1000.0, "μ": 1000.0,
                "u": 1000.0, "micro": 1000.0, "m": 1e6}


_APP_WORDS = {
    "WB": r"western|immunoblot\w*|\bwb\b|\bib\b",
    "IHC": r"immunohisto\w*|\bihc\b",
    "IF": r"immunofluoresc\w*|\bif\b",
    "ICC": r"immunocyto\w*|\bicc\b",
    "FACS": r"flow|\bfacs\b|cytometr\w*",
}


def dilution_for_app(raw: Any, app: str | None) -> dict | None:
    """'1:1000 for Western blotting and 1:300 for immunofluorescence' on a WB row -> 1:1000.
    The parse of the one segment that names this application, else None. 2026-09-26."""
    if not app or app not in _APP_WORDS:
        return None
    txt = _clean(raw)
    segs = re.split(r";|,(?!\d{3})|\band\b|\bor\b|\)|\(", txt)
    hit = [sg for sg in segs if _RX_RATIO.search(sg) and re.search(_APP_WORDS[app], sg)]
    others = [sg for sg in segs if _RX_RATIO.search(sg) and any(
        re.search(w, sg) for k, w in _APP_WORDS.items() if k != app)]
    if len(hit) == 1 and others:
        return to_dilution(hit[0])
    return None


def dilution_for_target(raw: Any, target: Any) -> dict | None:
    """'1:1,000 for most antibodies except grp75 (1:3,000), actin (1:3,000)' -> 3000 on the
    grp75 row, 1000 on any row the exceptions do not name. 2026-09-26."""
    txt = _clean(raw)
    if len(set(_RX_RATIO.findall(txt))) < 2:
        return None
    t = _clean(target)
    if t and len(t) >= 2:
        m = re.search(re.escape(t) + r"[^:;]{0,25}?(1\s*[:/]\s*\d[\d,]*)", txt)
        if m:
            return to_dilution(m.group(1))
    m = re.search(r"(1\s*[:/]\s*\d[\d,]*)[^.;]{0,30}?\b(?:most|all|other|remaining|rest)\b|"
                  r"\b(?:most|all|other|remaining|rest)\b[^.;]{0,30}?(1\s*[:/]\s*\d[\d,]*)", txt)
    if m and re.search(r"\bexcept\b|\bunless\b|\bother than\b", txt):
        named = [x for x in re.findall(r"([a-z0-9][\w\-/ ]{1,25}?)\s*\(\s*1\s*[:/]", txt)]
        if t and any(t in n or n.strip() in t for n in named if len(n.strip()) >= 2):
            return None
        return to_dilution(m.group(1) or m.group(2))
    return None


def to_dilution(raw: Any) -> dict:
    """What the paper said about how much antibody, in whichever unit it chose.

    '1:200' → ratio 200. '2 µg/mL' → ug_ml 2.0. Never converts between them: without the
    stock concentration that conversion is a guess. Six further forms are recognised, added
    2026-09-22, each stored in its own field so nothing is coerced into a unit it is not.
    """
    txt = _clean(raw)
    out: dict[str, Any] = {k: None for k in _DIL_FIELDS}
    if not txt:
        return out
    ratios = [int(x.replace(",", "")) for x in _RX_RATIO.findall(txt)]
    # 2026-09-26: "1:000" and "1:00" are misprints, not dilutions of 0; and a stated range
    # or an unassigned pair ("1:250-1:1000", "1:1000, 1:500") is not one number. The first
    # case records nothing; the second goes to `ratio_range` and counts as specified.
    ratios = [r for r in ratios if r >= 2]
    if len(set(ratios)) >= 2:
        out["ratio_range"] = [min(ratios), max(ratios)]
        return out
    if ratios:
        out["ratio"] = ratios[0]
        return out
    m = _RX_UGML_RANGE.search(txt)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        if lo < hi:
            out["ug_ml_range"] = [lo, hi]
            return out
    m = _RX_UGML.search(txt)
    if m:
        out["ug_ml"] = float(m.group(1))
        return out
    m = _RX_UG_TEST.search(txt)
    if m:
        out["ug_per_test"] = float(m.group(1))
        return out
    m = _RX_MGML.search(txt)
    if m:
        out["mg_ml"] = float(m.group(1))
        return out
    m = _RX_UG_CELLS.search(txt)
    if m:
        out["ug_per_1e6_cells"] = float(m.group(1))
        return out
    m = _RX_UL_IN.search(txt)
    if m:
        out["ul_per_volume"] = {"ul": float(m.group(1)), "in_ul": float(m.group(2))}
        return out
    m = _RX_UL_PER.search(txt)
    if m:
        out["ul_per_volume"] = {"ul": float(m.group(1)), "per": m.group(2).lower()}
        return out
    m = _RX_MOLAR.search(txt)
    if m:
        out["molar_nm"] = float(m.group(1)) * _MOLAR_TO_NM[m.group(2).lower()]
        return out
    # The two verbal forms come last, so a number anywhere in the sentence wins over them.
    if _RX_TITR.search(txt):
        out["titrated_not_reported"] = True
        return out
    if _RX_RTU.search(txt):
        out["ready_to_use"] = True
    return out


# Which of the above count as the paper having SPECIFIED the amount. `titrated_not_reported`
# deliberately does not: it is the countable middle state between a number and silence.
_DIL_SPECIFIED = ("ratio", "ratio_range", "ug_ml", "ug_ml_range", "mg_ml", "ul_per_volume",
                  "ug_per_test", "ug_per_1e6_cells", "molar_nm", "ready_to_use")


def dilution_specified(d: Any) -> bool:
    if not isinstance(d, dict) or d.get("stated") is not True:
        return False
    if any(d.get(k) is not None for k in _DIL_SPECIFIED):
        return True
    # Author-stated alternatives ("1/400-1/500", "1:500 or 1:1000") specify the amount
    # when every branch does; the scalar is left empty so no branch is chosen. 2026-09-26.
    br = [b for b in (d.get("alternatives") or []) if isinstance(b, dict)]
    return len(br) >= 2 and all(any(b.get(k) is not None for k in _DIL_SPECIFIED) for b in br)
