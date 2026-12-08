# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""methods-extract-v3: figure-legend sentences that name an antibody or a staining readout are
read, for antibodies only. A legend never supplies a protocol or a step."""

from protocol_gap_checker.assemble import assemble
from protocol_gap_checker.ingest.pmc_xml import read_pmc_xml
from protocol_gap_checker.reader.schema import STEPS
from protocol_gap_checker.verify import find_rrids

XML = b"""<?xml version="1.0"?>
<article><body>
<sec><title>Methods</title>
<p>Lysates were separated by SDS-PAGE and transferred to PVDF membranes.</p>
<p>Membranes were blocked in 5% milk for 1 h.</p>
</sec>
<sec><title>Results</title>
<fig id="f1"><label>Figure 1</label><caption><title>Loss of X.</title>
<p>Mice were weighed weekly. Blots were probed for GAPDH as a loading control. Scale bar, 50 um.</p></caption></fig>
<fig id="f2"><label>Figure 2</label><caption><p>Body weight over time. Data are mean and SD.</p></caption></fig>
</sec>
</body></article>"""

ANCHOR = "Lysates were separated by SDS-PAGE and transferred to PVDF membranes."
LEGEND = "Blots were probed for GAPDH as a loading control."


def doc():
    return read_pmc_xml(XML, "x.xml")


def test_only_matching_legend_sentences_are_kept():
    d = doc()
    legends = [p for p in d.parts if p.kind == "legend"]
    assert len(legends) == 1
    assert legends[0].text == "Figure 1 " + LEGEND
    assert "Scale bar" not in d.text and "Body weight" not in d.text


def app(technique, anchor, **steps):
    a = {"app": technique, "anchor_sentence": anchor,
         "sample": {"prep_type": {"value": None, "raw": None, "source_sentence": None},
                    "species": {"value": None, "source_sentence": None},
                    "tissue": {"value": None, "source_sentence": None}},
         "outsourced": {"stated": False, "kind": [], "provider": None, "raw": None, "source_sentence": None},
         "variants": []}
    for s in STEPS:
        a[s] = {"stated": s in steps, "entries": steps.get(s, [])}
    return a


def entry(sentence):
    base = {k: None for k in ("agent", "percent", "time_min", "temp_c", "temp_on_ice", "ph", "method",
                              "buffer", "device", "serum_host", "repeats", "stage", "value", "section_um",
                              "as_above_source_sentence")}
    base.update(raw="x", source_sentence=sentence, alternatives=[], as_above=False,
                stated_not_done=False, withheld=False)
    return base


def test_legend_gives_an_antibody_but_no_protocol_or_step():
    reply = {
        "applications": [app("WB", ANCHOR, washes=[entry(LEGEND)]), app("IHC", LEGEND)],
        "antibodies": [{"role": "primary", "reagent_class": "antibody", "target": "GAPDH", "target_not_stated": False,
                        "app": "", "app_assignment": "not_stated", "vendor": None, "catalogue": None, "clone": None,
                        "lot": None, "rrid": None, "host": None, "provenance": "unstated", "conjugate": None,
                        "conjugate_type": None, "dilution": {"raw": None}, "variant_label": None,
                        "source_sentence": LEGEND, "table_row": None}],
        "protocol_citation": {"stated": False, "kind": None, "reference": None, "doi": None, "source_sentence": None},
        "supplementary_referenced": False, "notes": [],
    }
    d = doc()
    r = assemble(reply, d, find_rrids(d.text), "test-model|methods-extract-v3")
    assert [p["technique"] for p in r["protocols"]] == ["WB"]          # the IHC anchor was a legend
    assert r["protocols"][0]["steps"]["washes"]["outcome"] == 0       # the wash quote was a legend
    assert [a["target"] for a in r["antibodies"]] == ["GAPDH"]        # the antibody stays
    assert sum(x["reason"] == "legend_supplies_antibodies_only" for x in r["dropped"]) == 2
