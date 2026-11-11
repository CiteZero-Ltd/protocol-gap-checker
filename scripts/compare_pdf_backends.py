# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compare PDF backends against the same paper's PMC XML. Prints numbers only, never text.

For each paper folder given (each holding article/*.xml and article/*.pdf), splits the
XML Methods into sentences and reports the share found intact (whitespace collapsed) in
each backend's PDF Methods text. A sentence the model cannot see intact cannot be quoted
as evidence, so this is the share of the Methods the PDF route can use.

    python scripts/compare_pdf_backends.py <paper_dir> [<paper_dir> ...]
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

from protocol_gap_checker.ingest.pdf import BACKENDS, read_pdf
from protocol_gap_checker.ingest.pmc_xml import read_pmc_xml
from protocol_gap_checker.verify import SourceText

STAIN = re.compile(r"antibod|block|incubat|wash|retriev|permeabili|fix|dilut|DAB|ECL|secondary", re.I)


def sentences(text: str) -> list[str]:
    out = []
    for part in re.split(r"(?<=[.;])\s+(?=[A-Z(])", re.sub(r"\s+", " ", text)):
        part = part.strip()
        if len(part) >= 40:
            out.append(part)
    return out


def main(dirs: list[str]) -> None:
    print(f"{'paper':<14}{'backend':<12}{'sec':>6}{'all':>8}{'stain':>8}{'chars':>9}")
    for d in dirs:
        d = Path(d)
        xml = next((d / "article").glob("*.xml"))
        pdf = next((d / "article").glob("*.pdf"))
        xml_doc = read_pmc_xml(xml)
        sents = [s for p in xml_doc.parts if p.kind == "methods" for s in sentences(p.text)]
        stain = [s for s in sents if STAIN.search(s)]
        for name in BACKENDS:
            t0 = time.perf_counter()
            doc = read_pdf(pdf, backend=name)
            secs = time.perf_counter() - t0
            src = SourceText(doc.text)
            ok = sum(src.check(s).verified for s in sents)
            ok_st = sum(src.check(s).verified for s in stain)
            print(f"{d.name:<14}{name:<12}{secs:>6.1f}{ok / len(sents):>8.0%}"
                  f"{ok_st / max(1, len(stain)):>8.0%}{len(doc.text):>9,}")
        print(f"{'':<14}{'(xml)':<12}{'':>6}{len(sents):>8}{len(stain):>8}{len(xml_doc.text):>9,}")


if __name__ == "__main__":
    main(sys.argv[1:])
