# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A literal re-statement of the audit's completeness rule, used only to test that the
config-driven evaluator gives the same answers.

Written from the logic of completeness_rule_reference.py (an independent rebuild of the
2026-09-29 rule). That file is not in this repository and none of its code is copied:
it runs on the audit's analysis tables. This keeps its decisions and drops the tables.

Input: the applicable step rows of each protocol (the audit's steps table only ever held
applicable steps) and the paper's antibody rows.
"""

ESS = {
    "WB": {"blocking", "primary_incubation", "detection"},
    "FACS": {"primary_incubation"},
    "IHC": {"fixation", "blocking", "primary_incubation", "detection"},
    "IF": {"fixation", "blocking", "primary_incubation", "detection"},
    "ICC": {"fixation", "blocking", "primary_incubation", "detection"},
}
RETRIEVAL_PREPS = {"ffpe", "tissue_microarray", "archival_clinical"}


def reference_paper(step_rows, antibodies):
    """step_rows: list of dicts with protocol_id, technique, step, outcome (0/1/2), prep_type.
    antibodies: list of dicts with role, technique, conjugate_type, scored (bool).
    Returns {protocol_id: {step: ok}} for the main reading."""
    scored_primaries = [a for a in antibodies if a["role"] == "primary" and a["scored"]]

    need = {}
    for a in scored_primaries:
        if a["technique"] is None:
            continue
        t = a["technique"]
        need[t] = need.get(t, False) or a["conjugate_type"] in (None, "biotin")

    facs_sec = any(a["role"] == "secondary" and a["technique"] == "FACS" for a in antibodies) or any(
        a["technique"] == "FACS" and a["conjugate_type"] == "biotin" for a in scored_primaries
    )

    def ess(t, s, prep):
        if s == "secondary_incubation":
            if t == "FACS":
                return facs_sec
            return need.get(t, True)
        if s == "retrieval":
            return t in ("IHC", "IF", "ICC") and prep in RETRIEVAL_PREPS
        return s in ESS[t]

    out = {}
    for r in step_rows:
        o = r["outcome"]
        if r["step"] == "washes":
            ok = o >= 1
        elif ess(r["technique"], r["step"], r["prep_type"]):
            ok = o == 2
        else:
            ok = o != 1
        out.setdefault(r["protocol_id"], {})[r["step"]] = ok
    return out
