# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read the human coding: the guided form's CSV export, or the older coding workbook.

Two sources, read into the same Coding records:
- **Form export (CSV)**, from the guided coding form (FROM_AMIT/answers/A-0030.md): one
  Protocols row per paper x technique with the columns Paper ID, Coder, Technique, Sample,
  Mode and one column per step (exact headers in STEP_COLUMNS), codes 0 / 1 / 2 / X / NA.
  A CSV without these columns (the Papers or Antibodies export) is skipped with a note.
- **Coding workbook v1.0 (.xlsx)**: the Papers sheet gives the coder for each paper; the
  Protocols sheet gives the codes, as above.
A folder may be given instead of files: every .csv and .xlsx in it is read.

Ground truth covers only the first-described protocol per technique, and only BLIND
coding: rows whose Mode is "verify" (or files named verify_*) are left out, because
verified papers start from computer answers and are not independent of a computer reader.
Rows whose Paper ID starts with EXAMPLE are examples and are skipped.

Test material is refused unless allow_synthetic=True, which only the tests pass, so
synthetic codes can never become real ground truth: a workbook whose "Read me" sheet says
SYNTHETIC, a CSV whose Mode is "synthetic", or any file in a folder named toy_truth.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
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


TECHNIQUE_WORDS = {"FLOW CYTOMETRY": "FACS", "FLOW": "FACS"}
_FILE_NAME = re.compile(r"^(blind30|verify_batch\d+)_([A-Za-z]{1,6})_", re.I)


def _technique(v) -> str:
    t = str(v or "").strip().upper()
    return TECHNIQUE_WORDS.get(t, t)


def _mode_from_name(path: Path) -> str | None:
    m = _FILE_NAME.match(path.name)
    return None if not m else ("verify" if m.group(1).lower().startswith("verify") else "blind")


def _expand(paths) -> list[Path]:
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += sorted(q for q in p.iterdir() if q.suffix.lower() in (".csv", ".xlsx")
                          and not q.name.startswith(("~$", ".")))
        else:
            out.append(p)
    return out


def _add_rows(t: Truth, name: str, rows, coder_for, mode_default: str | None) -> None:
    """rows: iterable of (row number, dict of column -> value). coder_for(pid, row) -> coder or None."""
    seen: set[tuple[str, str, str]] = set()
    left_out = 0
    for i, r in rows:
        pid = str(r.get("Paper ID") or "").strip()
        if not pid or pid.upper().startswith("EXAMPLE"):
            continue
        mode = str(r.get("Mode") or "").strip().lower() or mode_default
        if mode == "verify":
            left_out += 1
            continue
        tech = _technique(r.get("Technique"))
        if tech not in TECHNIQUES:
            t.warnings.append(f"{name} row {i}: technique '{r.get('Technique')}' not recognised; row skipped.")
            continue
        coder = coder_for(pid, r)
        if coder is None:
            coder = f"unnamed ({name})"
            t.warnings.append(f"{name}: no coder given for {pid}; counted as '{coder}'.")
        if (pid, tech, coder) in seen:
            t.warnings.append(f"{name} row {i}: second {tech} row for {pid} by {coder}; only the first "
                              "(first-described protocol) is used.")
            continue
        seen.add((pid, tech, coder))
        steps = {}
        for col, step in STEP_COLUMNS.items():
            ok, code = _code(r.get(col))
            if ok:
                steps[step] = code
            elif code is not None:
                t.warnings.append(f"{name} row {i} ({pid} {tech}): '{col}' = '{code}' is not 0/1/2/X/NA; cell skipped.")
            else:
                t.warnings.append(f"{name} row {i} ({pid} {tech}): '{col}' left blank; cell skipped.")
        t.codings.append(Coding(pid, tech, coder, name, steps, str(r.get("Sample") or "").strip() or None))
    if left_out:
        t.warnings.append(f"{name}: {left_out} verification-mode row(s) left out; only blind coding is ground truth.")


def _read_csv(t: Truth, p: Path, data: bytes, allow_synthetic: bool) -> None:
    text = data.decode("utf-8-sig")  # Excel adds a byte-order mark
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    reader.fieldnames = header
    missing = [c for c in ("Paper ID", "Technique", *STEP_COLUMNS) if c not in header]
    if missing:
        t.warnings.append(f"{p.name}: not a Protocols export (no column {missing[0]!r}); file skipped.")
        return
    rows = [(i, r) for i, r in enumerate(reader, start=2)]
    if "toy_truth" in p.parts or any(str(r.get("Mode") or "").strip().lower() == "synthetic" for _, r in rows):
        if not allow_synthetic:
            raise SyntheticTruthRefused(f"{p} is marked synthetic test material and cannot be ground truth.")
        t.synthetic = True
        for _, r in rows:
            if str(r.get("Mode") or "").strip().lower() == "synthetic":
                r["Mode"] = "blind"
    m = _FILE_NAME.match(p.name)
    from_name = m.group(2).upper() if m else None
    if "Coder" not in header and from_name is None:
        t.warnings.append(f"{p.name}: no Coder column and the file name does not give initials.")
    _add_rows(t, p.name, rows, lambda pid, r: str(r.get("Coder") or "").strip() or from_name, _mode_from_name(p))


def _read_workbook(t: Truth, p: Path, allow_synthetic: bool) -> None:
    try:
        import openpyxl
    except ImportError as e:  # pragma: no cover
        raise SystemExit("Reading the coding workbook needs openpyxl: pip install 'protocol-gap-checker[eval]'") from e
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    try:
        if _is_synthetic(wb, p):
            if not allow_synthetic:
                raise SyntheticTruthRefused(f"{p} is marked synthetic test material and cannot be ground truth.")
            t.synthetic = True
        coder_of: dict[str, str] = {}
        for r in _rows(wb["Papers"]):
            pid = str(r.get("Paper ID") or "").strip()
            if pid and not pid.upper().startswith("EXAMPLE"):
                coder_of[pid] = str(r.get("Coder") or "").strip() or f"unnamed ({p.name})"
        _add_rows(t, f"{p.name} Protocols", enumerate(_rows(wb["Protocols"]), start=2),
                  lambda pid, r: coder_of.get(pid), _mode_from_name(p))
    finally:
        wb.close()


def load_truth(paths: list[str | Path], allow_synthetic: bool = False) -> Truth:
    t = Truth()
    files = _expand(paths)
    if not files:
        raise ValueError("No coding files found (expected the form's .csv export or a coding workbook .xlsx).")
    for p in files:
        data = p.read_bytes()
        t.files[p.name] = hashlib.sha256(data).hexdigest()
        if p.suffix.lower() == ".csv":
            _read_csv(t, p, data, allow_synthetic)
        else:
            with warnings.catch_warnings():  # the drop-down lists use an extension openpyxl does not read;
                warnings.simplefilter("ignore", UserWarning)  # read-only sheets are read lazily, so cover it all
                _read_workbook(t, p, allow_synthetic)
    return t
