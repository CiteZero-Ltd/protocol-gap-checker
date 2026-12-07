# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Assemble a hand-written model reply for the synthetic article. No model is called."""

from pathlib import Path

from protocol_gap_checker.assemble import assemble
from protocol_gap_checker.ingest import load
from protocol_gap_checker.reader.schema import STEPS
from protocol_gap_checker.verify import find_rrids

FIX = Path(__file__).parent / "fixtures" / "xml" / "synthetic_article.xml"


def entry(sentence, raw, **fields):
    base = {k: None for k in ("agent", "percent", "time_min", "temp_c", "temp_on_ice", "ph", "method",
                              "buffer", "device", "serum_host", "repeats", "stage", "value", "section_um",
                              "as_above_source_sentence")}
    base.update(raw=raw, source_sentence=sentence, alternatives=[], as_above=False,
                stated_not_done=False, withheld=False)
    base.update(fields)
    return base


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


S_BLOCK = ("Membranes were blocked in 5% non-fat milk in TBST for 1 h at room temperature and incubated "
           "overnight at 4 °C with anti-Example (Acme, ab00001, 1:1000).")
S_ECL = "Signal was developed with ECL."
S_ANCHOR = "Lysates were separated by SDS-PAGE and transferred to PVDF membranes."

REPLY = {
    "applications": [
        app("WB", S_ANCHOR,
            blocking=[entry(S_BLOCK, "5% non-fat milk in TBST for 1 h at room temperature",
                            agent="milk", percent=5, time_min=60, temp_c=20)],
            primary_incubation=[entry(S_BLOCK, "overnight at 4 °C", time_min=960, temp_c=4)],
            detection=[entry(S_ECL, "ECL", value="ecl")],
            # paraphrase: must be dropped
            washes=[entry("Membranes were washed three times in TBST.", "three times in TBST", buffer="tbst")]),
        app("IHC", "This anchor sentence is not in the text."),
    ],
    "antibodies": [
        {"role": "primary", "reagent_class": "antibody", "target": "Example", "target_not_stated": False,
         "app": "WB", "app_assignment": None, "vendor": "Acme", "catalogue": "ab00001", "clone": None,
         "lot": None, "rrid": "AB_9999999", "host": None, "provenance": "commercial", "conjugate": None,
         "conjugate_type": None,
         "dilution": {"raw": "1:1000"},
         "variant_label": None, "source_sentence": S_BLOCK, "table_row": None},
    ],
    "protocol_citation": {"stated": False, "kind": None, "reference": None, "doi": None, "source_sentence": None},
    "supplementary_referenced": True,
    "notes": [],
}


def run():
    doc = load(FIX)
    return assemble(REPLY, doc, find_rrids(doc.text), "test-model|methods-extract-v1")


def test_protocol_without_verified_anchor_is_dropped():
    r = run()
    assert [p["technique"] for p in r["protocols"]] == ["WB"]
    assert any(d["reason"] == "protocol_dropped_no_verified_anchor" for d in r["dropped"])


def test_paraphrased_quote_dropped_so_washes_become_a_possible_gap():
    r = run()
    assert r["protocols"][0]["steps"]["washes"]["outcome"] == 0
    f = [f for f in r["findings"] if f["step"] == "washes"]
    assert f and f[0]["message"].startswith("Possible gap")
    assert f[0]["evidence"][0]["role"] == "anchor" and f[0]["evidence"][0]["verified"]


def test_secondary_gap_cites_the_unconjugated_primary_as_trigger():
    r = run()
    f = next(f for f in r["findings"] if f["step"] == "secondary_incubation")
    assert [e["role"] for e in f["evidence"]] == ["anchor", "trigger"]


def test_invented_rrid_removed_catalogue_kept():
    r = run()
    ab = r["antibodies"][0]
    assert ab["rrid"] is None and ab["catalogue"] == "ab00001"
    assert any(d["reason"] == "rrid_not_found_by_scan" for d in r["dropped"])


def test_specified_steps_pass_and_never_say_missing():
    r = run()
    st = r["protocols"][0]["steps"]
    assert st["blocking"]["outcome"] == 2 and st["blocking"]["rule_result"] == "pass"
    assert st["detection"]["outcome"] == 2
    assert all("Missing" not in f["message"] for f in r["findings"])


def test_every_finding_has_verified_evidence():
    for f in run()["findings"]:
        assert f["evidence"] and all(e["verified"] for e in f["evidence"])


def test_temperature_range_kept_as_written_and_infers_heat_retrieval():
    import copy
    reply = copy.deepcopy(REPLY)
    reply["applications"][0]["retrieval"] = {"stated": True, "entries": [
        entry(S_BLOCK, "98-100", temp_c="98-100", buffer="citrate")]}
    doc = load(FIX)
    r = assemble(reply, doc, find_rrids(doc.text), "test-model|methods-extract-v1")
    e = r["protocols"][0]["steps"]["retrieval"]["entries"][0]
    assert e["values"]["temp_c"] == "98-100"
    assert e["values"]["method"] == "hier" and e["inferred_fields"] == ["method"]


def test_dilution_parsed_and_counted():
    d = run()["antibodies"][0]["dilution"]
    assert d["stated"] and d["ratio"] == 1000 and d["counted"]


def _with_antibody(**changes):
    import copy
    reply = copy.deepcopy(REPLY)
    reply["antibodies"][0].update(changes)
    doc = load(FIX)
    return assemble(reply, doc, find_rrids(doc.text), "test-model|methods-extract-v2")


def test_identified_primary_with_counted_dilution_has_no_antibody_finding():
    # RRID dropped by the scan, but supplier + catalogue identify it
    assert not [f for f in run()["findings"] if f["kind"].startswith(("antibody", "dilution"))]


def test_unidentified_primary_and_missing_amount_are_possible_gaps():
    r = _with_antibody(catalogue=None, dilution={"raw": None})
    kinds = {f["kind"]: f for f in r["findings"] if f["step"] is None}
    assert set(kinds) == {"antibody_not_identified", "dilution_not_counted"}
    f = kinds["antibody_not_identified"]
    assert f["message"].startswith("Possible gap") and "only the supplier" in f["message"]
    assert f["evidence"][0]["verified"] and f["protocol_id"] == "Ab1"


def test_dilution_not_in_text_is_dropped():
    r = _with_antibody(dilution={"raw": "1:5000"})
    assert any(d["reason"] == "dilution_not_verbatim" for d in r["dropped"])
    assert any(f["kind"] == "dilution_not_counted" for f in r["findings"])


def test_non_antibody_reagent_gets_no_antibody_finding():
    r = _with_antibody(reagent_class="multimer", catalogue=None, dilution={"raw": None})
    assert not [f for f in r["findings"] if f["step"] is None]
