# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The JSON schema the model's reply must follow (prompts/methods-extract-v2.md).

The schema is shown to the model in the prompt and the reply is validated against it
here (jsonschema), with one retry on failure. The API's grammar-constrained output was
tried first and refused this schema as too large (Nov 2026); the method needs its detail.

Every field is required and "not given" is written as an empty string "". Numbers are
written as text ("60") and parsed by the program; flags are booleans. Absence of a step
is always explicit: `stated: false`. `normalise_reply` turns "" back into None.
"""

from __future__ import annotations

import re

STEPS = [
    "fixation", "retrieval", "permeabilization", "blocking", "primary_incubation",
    "secondary_incubation", "washes", "detection", "section_thickness",
    "peroxidase_quench", "biotin_block", "autofluorescence_quench",
]
TECHNIQUES = ["WB", "IHC", "IF", "ICC", "FACS"]
PREP_TYPES = [
    "ffpe", "frozen_fixed", "frozen_fresh", "tissue_section_unspecified", "tissue_microarray",
    "archival_clinical", "cultured_cells", "cell_suspension", "whole_blood", "organoid",
    "tissue_lysate", "whole_mount", "other",
]


def _n(t: str) -> dict:
    """A field that may be not given: a required string, "" when the text does not give it.
    Numbers and free text both travel as strings; the program parses numbers."""
    if t == "boolean":
        return {"type": "boolean"}
    return {"type": "string"}


def _enum(values: list[str]) -> dict:
    return {"type": "string", "enum": ["", *values]}


def _opt(schema: dict) -> dict:
    return schema


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


ALTERNATIVE = _obj({
    "raw": _n("string"),
    "time_min": _n("number"),
    "temp_c": _n("number"),
    "temp_on_ice": _n("boolean"),
})

ENTRY = _obj({
    "raw": {"type": "string"},
    "source_sentence": {"type": "string"},
    # step parameters (only those that belong to the step are read)
    "agent": _n("string"),
    "percent": _n("number"),
    "time_min": _n("number"),
    "temp_c": _n("number"),
    "temp_on_ice": _n("boolean"),
    "ph": _n("number"),
    "method": _enum(["hier", "pier", "none", "other"]),
    "buffer": _n("string"),
    "device": _n("string"),
    "serum_host": _n("string"),
    "repeats": _n("integer"),
    "stage": _enum(["pre_primary", "post_primary", "post_secondary", "unspecified"]),
    "value": _enum(["dab", "fluorescent", "ecl", "near_infrared", "ap_fast_red", "proprietary", "other"]),
    "section_um": _n("number"),
    "alternatives": _opt({"type": "array", "items": ALTERNATIVE}),
    # provenance flags (left out when false)
    "as_above": _n("boolean"),
    "as_above_source_sentence": _n("string"),
    "as_above_app": _enum(TECHNIQUES),
    "stated_not_done": _n("boolean"),
    "withheld": _n("boolean"),
})

STEP = _obj({"stated": {"type": "boolean"}, "entries": {"type": "array", "items": {"$ref": "#/$defs/entry"}}})

QUOTED_VALUE = _obj({"value": _n("string"), "source_sentence": _n("string")})

SAMPLE = _obj({
    "prep_type": _obj({"value": _enum(PREP_TYPES), "raw": _n("string"), "source_sentence": _n("string")}),
    "species": QUOTED_VALUE,
    "tissue": QUOTED_VALUE,
})

OUTSOURCED = _obj({
    "stated": {"type": "boolean"},
    "kind": {"type": "array", "items": {"type": "string", "enum": [
        "core_facility", "cro", "automated_platform", "vendor_kit", "clinical_routine"]}},
    "provider": _n("string"),
    "raw": _n("string"),
    "source_sentence": _n("string"),
})

DIFFERING_STEP = _obj({
    "step": {"type": "string", "enum": STEPS},
    "stated": {"type": "boolean"},
    "entries": {"type": "array", "items": {"$ref": "#/$defs/entry"}},
})

VARIANT = _obj({
    "label": {"type": "string"},
    "anchor_sentence": _n("string"),
    "inherits_base": {"type": "boolean"},
    "inherits_sentence": _n("string"),
    "prep_type": _enum(PREP_TYPES),
    "outsourced": OUTSOURCED,
    "differing_steps": {"type": "array", "items": {"$ref": "#/$defs/step_item"}},
    "note": _n("string"),
})

# Ruling 26 (A-0061 item 6): the buffer the antibodies were stained in, for FACS, IF and ICC.
STAIN_BUFFER = _obj({
    "stated": {"type": "boolean"},
    "named_only": _n("boolean"),
    "composition": _n("string"),
    "raw": _n("string"),
    "source_sentence": _n("string"),
})

APPLICATION = _obj({
    "app": {"type": "string", "enum": TECHNIQUES},
    "anchor_sentence": {"type": "string"},
    "sample": SAMPLE,
    **{s: {"$ref": "#/$defs/step"} for s in STEPS},
    "stain_buffer": STAIN_BUFFER,
    "outsourced": OUTSOURCED,
    "variants": {"type": "array", "items": VARIANT},
})

# The amount as printed; the program parses it with the audit kit's own code (rules/dilution.py).
DILUTION = _obj({
    "raw": _n("string"),
})

ANTIBODY = _obj({
    "role": {"type": "string", "enum": ["primary", "secondary", "blocking"]},
    "reagent_class": {"type": "string", "enum": [
        "antibody", "multimer", "streptavidin", "viability_dye", "lectin", "labelled_ligand",
        "probe", "tracer", "dna_dye", "other"]},
    "target": _n("string"),
    "target_not_stated": _n("boolean"),
    "app": _enum(TECHNIQUES),
    "app_assignment": _enum(["not_stated"]),
    "vendor": _n("string"),
    "catalogue": _n("string"),
    "clone": _n("string"),
    "lot": _n("string"),
    "rrid": _n("string"),
    "host": _n("string"),
    "provenance": {"type": "string", "enum": ["commercial", "gift", "in_house", "unstated"]},
    "conjugate": _n("string"),
    "conjugate_type": _enum(["fluorochrome", "metal", "enzyme", "biotin", "oligo", "other"]),
    "dilution": _opt(DILUTION),
    "variant_label": _n("string"),
    "source_sentence": _n("string"),
    "table_row": _n("string"),
})

PROTOCOL_CITATION = _obj({
    "stated": {"type": "boolean"},
    "kind": _enum(["protocol_resource", "paper_reference", "supplied_here"]),
    "reference": _n("string"),
    "doi": _n("string"),
    "source_sentence": _n("string"),
})

RESPONSE_BODY = _obj({
    "applications": {"type": "array", "items": APPLICATION},
    "antibodies": {"type": "array", "items": ANTIBODY},
    "protocol_citation": PROTOCOL_CITATION,
    "supplementary_referenced": {"type": "boolean"},
    "notes": {"type": "array", "items": {"type": "string"}},
})


# Repeated parts are defined once and referenced, to keep the compiled grammar small.
RESPONSE = {**RESPONSE_BODY, "$defs": {"entry": ENTRY, "step": STEP, "step_item": DIFFERING_STEP}}


# --- turning "" back into "not given" ---------------------------------------------

NUMERIC_FIELDS = {"percent", "time_min", "temp_c", "ph", "section_um", "repeats"}


def normalise_reply(x, key: str | None = None, problems: list | None = None):
    """"" -> None everywhere; numeric fields parsed from text. A number that does not
    parse becomes None and is reported in `problems`."""
    if isinstance(x, dict):
        return {k: normalise_reply(v, k, problems) for k, v in x.items()}
    if isinstance(x, list):
        return [normalise_reply(v, key, problems) for v in x]
    if isinstance(x, str):
        s = x.strip()
        if s == "":
            return None
        if key in NUMERIC_FIELDS:
            try:
                return float(s.replace(",", ""))
            except ValueError:
                # A stated range ("98-100", "20–25") is kept as the paper wrote it, never averaged.
                if re.fullmatch(r"\d+(\.\d+)?\s*(-|–|to)\s*\d+(\.\d+)?", s):
                    return s
                if problems is not None:
                    problems.append({"where": key, "reason": "number_not_parsed", "quote": s})
                return None
        return x
    return x
