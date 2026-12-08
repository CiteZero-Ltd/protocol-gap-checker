# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Detection counts as stated when a fluorescent label or a fluorescence microscope is named
(human coding form, A-0031 decision 4). HRP alone still names no readout."""

from protocol_gap_checker.assemble import assemble
from protocol_gap_checker.ingest.document import Document, Part
from protocol_gap_checker.verify import find_rrids

from protocol_gap_checker.reader.schema import STEPS


def app(technique, anchor):
    a = {"app": technique, "anchor_sentence": anchor,
         "sample": {"prep_type": {"value": None, "raw": None, "source_sentence": None},
                    "species": {"value": None, "source_sentence": None},
                    "tissue": {"value": None, "source_sentence": None}},
         "outsourced": {"stated": False, "kind": [], "provider": None, "raw": None, "source_sentence": None},
         "variants": []}
    for s in STEPS:
        a[s] = {"stated": False, "entries": []}
    return a

ANCHOR = "Sections were fixed in 4% paraformaldehyde and stained for immunofluorescence."
SEC_FLUOR = "Sections were then incubated with Alexa Fluor 488 goat anti-rabbit IgG (Invitrogen, A11008, 1:500)."
SEC_HRP = "Sections were then incubated with HRP goat anti-rabbit IgG (Invitrogen, 31460, 1:500)."
SCOPE = "Images were acquired on a Zeiss LSM 980 confocal microscope."


def secondary(sentence, conjugate, ctype, technique="IF"):
    return {"role": "secondary", "reagent_class": "antibody", "target": "rabbit IgG", "target_not_stated": False,
            "app": technique, "app_assignment": None, "vendor": "Invitrogen", "catalogue": None, "clone": None,
            "lot": None, "rrid": None, "host": "goat", "provenance": "commercial", "conjugate": conjugate,
            "conjugate_type": ctype, "dilution": {"raw": "1:500"}, "variant_label": None,
            "source_sentence": sentence, "table_row": None}


def run(sentences, antibodies, technique="IF"):
    doc = Document([Part("methods", "Immunofluorescence", " ".join(sentences), "x.xml"),
                    Part("methods", "Statistics", "Data are mean ± SD. Images were acquired on a confocal microscope.", "x.xml")],
                   "pmc_xml")
    reply = {"applications": [app(technique, ANCHOR)], "antibodies": antibodies,
             "protocol_citation": {"stated": False, "kind": None, "reference": None, "doi": None,
                                   "source_sentence": None},
             "supplementary_referenced": False, "notes": []}
    return assemble(reply, doc, find_rrids(doc.text), "test-model|methods-extract-v2")


def detection(r):
    return r["protocols"][0]["steps"]["detection"]


def test_fluorochrome_secondary_states_detection():
    d = detection(run([ANCHOR, SEC_FLUOR], [secondary(SEC_FLUOR, "Alexa Fluor 488", "fluorochrome")]))
    assert d["outcome"] == 2 and d["provenance"] == "fluorochrome_conjugate"
    assert d["entries"][-1]["evidence"][0]["quote"] == SEC_FLUOR
    assert d["rule_result"] == "pass"


def test_microscope_in_the_same_section_states_detection():
    d = detection(run([ANCHOR, SEC_HRP, SCOPE], [secondary(SEC_HRP, "HRP", "enzyme")]))
    assert d["outcome"] == 2 and d["provenance"] == "fluorescence_microscope"
    assert d["entries"][-1]["evidence"][0]["quote"] == SCOPE


def test_hrp_alone_is_still_a_possible_gap():
    d = detection(run([ANCHOR, SEC_HRP], [secondary(SEC_HRP, "HRP", "enzyme")]))
    assert d["outcome"] == 0 and d["rule_result"] == "possible_gap"


def test_microscope_in_another_section_does_not_count():
    # the Statistics block names a confocal microscope; it is not this protocol's section
    d = detection(run([ANCHOR], []))
    assert d["outcome"] == 0


def test_a_secondary_of_another_technique_does_not_count():
    d = detection(run([ANCHOR, SEC_FLUOR], [secondary(SEC_FLUOR, "Alexa Fluor 488", "fluorochrome", "WB")]))
    assert d["outcome"] == 0


def test_mixed_hrp_and_fluorochrome_secondaries_settle_nothing():
    d = detection(run([ANCHOR, SEC_FLUOR, SEC_HRP], [secondary(SEC_FLUOR, "Alexa Fluor 488", "fluorochrome"),
                                                     secondary(SEC_HRP, "HRP", "enzyme")]))
    assert d["outcome"] == 0
