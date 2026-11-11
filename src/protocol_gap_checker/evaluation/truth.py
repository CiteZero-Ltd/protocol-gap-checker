# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read the human coding from coding-workbook.xlsx (v1.0, 29 September 2026).

One workbook per coder. The Papers sheet gives the coder for each paper; the Protocols
sheet gives one row per paper x technique, coded 0 / 1 / 2 / X / NA per step (coding
guide 5.1-5.3). Ground truth covers only the first-described protocol per technique.

Rows whose Paper ID starts with EXAMPLE are the workbook's own examples and are skipped.

A workbook whose "Read me" sheet says SYNTHETIC, or that sits in a folder named
toy_truth, is test material. It is refused unless allow_synthetic=True, which only the
tests pass: synthetic codes can never become real ground truth.
"""

from __future__ import annotations

import hashlib
import warnings
from dataclasses import dataclass, field
from pathlib import Path

STEP_COLUMNS = {
    "Fixation": "fixation",
    "Antigen retrieval": "retrieval",
    "Permeabilisation": "permeabilization",
    "Blocking": "blocking",
    "Primary incubation": "primary_incubation",
    "Secondary incubation": "secondary_incubation",
    "Washes": "washes",
    "Detection": "detection",
    "Section thickness": "section_thickness",
}
TECHNIQUES = {"WB", "IHC", "IF", "ICC", "FACS"}
CODES = {"0": 0, "1": 1, "2": 2, "X": "X", "NA": None}


class SyntheticTruthRefused(ValueError):
    pass


@dataclass
class Coding:
    paper: str
    technique: str
    coder: str
    source: str                      # workbook file name
    steps: dict[str, object]         # step -> 0 | 1 | 2 | "X" | None (NA); missing key = left blank
    sample: str | None = None


@dataclass
class Truth:
    codings: list[Coding] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)       # file name -> sha256
    warnings: list[str] = field(default_factory=list)
    synthetic: bool = False


def _code(v) -> tuple[bool, object]:
    """(valid, code). Blank cells are (False, None) and are reported, not guessed."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return False, None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip().upper()
    if s in CODES:
        return True, CODES[s]
    return False, s


def _rows(ws):
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows, [])]
    for r in rows:
        yield dict(zip(header, r))


def _is_synthetic(wb, path: Path) -> bool:
    if "toy_truth" in path.parts:
        return True
    if "Read me" in wb.sheetnames:
        for row in wb["Read me"].iter_rows(values_only=True, max_row=5):
            if any(isinstance(c, str) and "SYNTHETIC" in c.upper() for c in row):
                return True
    return False


def load_truth(paths: list[str | Path], allow_synthetic: bool = False) -> Truth:
    try:
        import openpyxl
    except ImportError as e:  # pragma: no cover
        raise SystemExit("Reading the coding workbook needs openpyxl: pip install 'protocol-gap-checker[eval]'") from e

    t = Truth()
    for p in map(Path, paths):
        data = p.read_bytes()
        t.files[p.name] = hashlib.sha256(data).hexdigest()
        with warnings.catch_warnings():  # the drop-down lists use an extension openpyxl does not read
            warnings.simplefilter("ignore", UserWarning)
            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        if _is_synthetic(wb, p):
            if not allow_synthetic:
                raise SyntheticTruthRefused(f"{p} is marked synthetic test material and cannot be ground truth.")
            t.synthetic = True

        coder_of: dict[str, str] = {}
        for r in _rows(wb["Papers"]):
            pid = str(r.get("Paper ID") or "").strip()
            if pid and not pid.upper().startswith("EXAMPLE"):
                coder_of[pid] = str(r.get("Coder") or "").strip() or f"unnamed ({p.name})"

        seen: set[tuple[str, str]] = set()
        for i, r in enumerate(_rows(wb["Protocols"]), start=2):
            pid = str(r.get("Paper ID") or "").strip()
            if not pid or pid.upper().startswith("EXAMPLE"):
                continue
            tech = str(r.get("Technique") or "").strip().upper()
            if tech not in TECHNIQUES:
                t.warnings.append(f"{p.name} Protocols row {i}: technique '{r.get('Technique')}' not recognised; row skipped.")
                continue
            if (pid, tech) in seen:
                t.warnings.append(f"{p.name} Protocols row {i}: second {tech} row for {pid}; only the first "
                                  "(first-described protocol) is used.")
                continue
            seen.add((pid, tech))
            coder = coder_of.get(pid)
            if coder is None:
                coder = f"unnamed ({p.name})"
                t.warnings.append(f"{p.name}: {pid} is on Protocols but not on Papers; coder unknown.")
            steps = {}
            for col, step in STEP_COLUMNS.items():
                ok, code = _code(r.get(col))
                if ok:
                    steps[step] = code
                elif code is not None:
                    t.warnings.append(f"{p.name} Protocols row {i} ({pid} {tech}): '{col}' = '{code}' is not "
                                      "0/1/2/X/NA; cell skipped.")
                else:
                    t.warnings.append(f"{p.name} Protocols row {i} ({pid} {tech}): '{col}' left blank; cell skipped.")
            t.codings.append(Coding(pid, tech, coder, p.name, steps, str(r.get("Sample") or "").strip() or None))
        wb.close()
    return t
