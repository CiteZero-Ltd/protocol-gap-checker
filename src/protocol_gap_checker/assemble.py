# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Model reply -> checked result. No model is involved here.

1. Every quotation is checked against the text the model saw. A value whose quotation
   fails is dropped and listed under `dropped`. A protocol whose anchor sentence fails is
   dropped: no evidence, no finding.
2. RRIDs must be ones the regex found; catalogue numbers must occur verbatim.
3. Each step becomes 0 not stated / 1 named only / 2 specified (config/specified_fields.yaml),
   with provenance stated, inherited (as above, or a variant that says it follows the
   first protocol) or inferred (a value derived by a written rule).
4. The completeness rule (config/rules/) is applied, and each failing step becomes a
   finding worded "possible gap" unless config/claims.yaml says its accuracy is measured.
"""

from __future__ import annotations

import copy
import hashlib
import re
from pathlib import Path

import yaml

from . import __version__
from .ingest.document import Document
from .rules import Antibody, Paper, Protocol, evaluate_paper, load_rule
from .rules import dilution as D
from .rules.evaluator import Rule, _config_dir, _identified
from .reader.schema import normalise_reply
from .verify import SourceText

RESULT_SCHEMA = "gapcheck-result/0.1"
INFO_STEPS = ["peroxidase_quench", "biotin_block", "autofluorescence_quench"]
NUMERIC = ["percent", "time_min", "temp_c", "ph", "section_um", "repeats"]
_TEXTUAL_NUMBER = re.compile(r"\d|overnight|room temperature|\bRT\b|ambient|on ice", re.I)


def _lowest(v) -> float:
    """A number, or the lower end of a stated range such as "98-100"; 0 when absent."""
    if v is None:
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    m = re.match(r"\s*(\d+(\.\d+)?)", str(v))
    return float(m.group(1)) if m else 0.0


# Fields whose value comes from a fixed list ending in the catch-all "other" (prompt enums).
_TOKEN_FIELD = {"retrieval": "method", "detection": "value"}
_EMPTY = (None, "", [])


def _entry_specified(values: dict, fields: list[str]) -> bool:
    """One entry carries a detail, as the audit kit's `_slot_parameterised_one`."""
    scalar = [f for f in fields if f not in ("alternatives", "temp_on_ice")]
    if any(values.get(f) not in _EMPTY for f in scalar):
        return True
    if "temp_c" in fields and values.get("temp_on_ice") is True:
        return True
    branches = [b for b in (values.get("alternatives") or []) if isinstance(b, dict)]
    return ("alternatives" in fields and len(branches) >= 2
            and all(any(b.get(k) is not None for k in scalar) for b in branches))


def _entry_unmapped_only(step: str, values: dict, fields: list[str]) -> bool:
    """The only detail is the catch-all token "other", as the kit's `_slot_unmapped_only_one`."""
    tf = _TOKEN_FIELD.get(step)
    if not tf or values.get(tf) != "other":
        return False
    return not any(values.get(k) not in _EMPTY for k in fields if k not in (tf, "alternatives", "temp_on_ice"))


def _specified(step: str, entries: list[dict], fields: list[str]) -> bool:
    """A stated step is specified when EVERY entry carries a detail and not every entry is
    'other' alone: the kit's `slot_parameterised` and not `slot_unmapped_only`."""
    vals = [r["values"] for r in entries]
    return (all(_entry_specified(v, fields) for v in vals)
            and not all(_entry_unmapped_only(step, v, fields) for v in vals))


def _yaml(name: str) -> dict:
    return yaml.safe_load((_config_dir() / name).read_text(encoding="utf-8"))


class Assembler:
    def __init__(self, doc: Document, rrids: list[str], rule: Rule | None = None,
                 model_key: str = "unknown"):
        self.doc = doc
        self.src = SourceText(doc.text)
        self.rrids = set(rrids)
        self.rule = rule or load_rule()
        self.fields = _yaml("specified_fields.yaml")
        self.questions = _yaml("questions.yaml")
        self.claims = _yaml("claims.yaml").get("measured", {}).get(model_key, {}) or {}
        self.dropped: list[dict] = []
        self.legend_spans = doc.spans("legend")

    # --- evidence ---------------------------------------------------------------
    def ev(self, quote: str | None, role: str, where: str, legend_ok: bool = False) -> dict | None:
        c = self.src.check(quote)
        if c.verified and not legend_ok and any(a <= c.start < b for a, b in self.legend_spans):
            # methods-extract-v3: a figure legend supplies antibodies only, never a protocol or a step
            self.dropped.append({"where": where, "reason": "legend_supplies_antibodies_only", "quote": quote})
            return None
        if c.verified:
            return {"role": role, "quote": quote, "verified": True, "start": c.start, "end": c.end}
        if quote:
            self.dropped.append({"where": where, "reason": c.reason, "quote": quote})
        return None

    def table_row_ok(self, row: str | None) -> bool:
        """A reassembled table row: every distinctive token (has a digit, or > 6 letters)
        must occur in the text (SCHEMA.md 2026-09-18). Weaker than a sentence check."""
        if not row:
            return False
        tokens = [t for t in re.split(r"[\s|;,()]+", row) if t and (re.search(r"\d", t) or len(t) > 6)]
        return bool(tokens) and all(t in self.src.normalised for t in tokens)

    # --- steps --------------------------------------------------------------------
    def entry(self, step: str, e: dict, where: str, technique: str | None = None) -> dict | None:
        main = self.ev(e.get("source_sentence"), "value", where)
        if main is None:
            return None
        # A-0107 item 1: "as described above" is credited only from a protocol "of the same
        # method in that paper". Pointing to another method, or to no method the reply names,
        # is not credited, and inherited slots that are not credited count as nothing.
        if e.get("as_above") and technique and e.get("as_above_app") != technique:
            self.dropped.append({"where": where, "reason": "as_above_not_same_method",
                                 "quote": e.get("source_sentence")})
            return None
        e = dict(e)
        evidence = [main]
        provenance = "stated"
        if e.get("as_above"):
            earlier = self.ev(e.get("as_above_source_sentence"), "inherited_from", where)
            if earlier:
                evidence.append(earlier)
                provenance = "inherited"
        basis = " ".join(x for x in (e.get("raw"), e.get("source_sentence"),
                                     e.get("as_above_source_sentence")) if x)
        for f in NUMERIC:
            if e.get(f) is not None and not _TEXTUAL_NUMBER.search(basis):
                self.dropped.append({"where": f"{where}.{f}", "reason": "number_not_in_text", "quote": e.get("raw")})
                e[f] = None
        inferred = []
        if step == "retrieval" and not e.get("method") and _lowest(e.get("temp_c")) >= 80:
            e["method"] = "hier"
            inferred.append("method")  # heat retrieval inferred from >= 80 °C, as the audit did
        keep = {k: v for k, v in e.items()
                if k in self.fields.get(step, []) or k in ("raw", "stage", "device", "withheld", "stated_not_done")}
        return {"values": keep, "evidence": evidence, "provenance": provenance, "inferred_fields": inferred}

    def step_result(self, step: str, s: dict | None, where: str, technique: str | None = None) -> dict:
        entries = []
        if s and s.get("stated"):
            for i, e in enumerate(s.get("entries", [])):
                r = self.entry(step, e, f"{where}.{step}[{i}]", technique)
                if r:
                    entries.append(r)
        if not entries:
            return {"step": step, "outcome": 0, "provenance": None, "entries": []}
        if any(r["values"].get("stated_not_done") for r in entries):
            outcome: int | str = "X"
        else:
            specified = _specified(step, entries, self.fields.get(step, []))
            if step in self.fields.get("no_named_only", []):
                outcome = 2 if specified else 0
            else:
                outcome = 2 if specified else 1
        provs = {r["provenance"] for r in entries}
        provenance = "inherited" if provs == {"inherited"} else "stated"
        if any(r["inferred_fields"] for r in entries) and provenance == "stated":
            provenance = "stated"  # inferred fields are listed per entry; the step itself was stated
        return {"step": step, "outcome": outcome, "provenance": provenance, "entries": entries}

    def stain_buffer_as_blocking(self, steps: dict, sb: dict | None, where: str) -> None:
        """Rami's ruling D5 (2026-09-22), as the kit's `derive_coverage`: when no blocking is
        stated, a stain buffer whose composition names a protein (ruling 26, `stated: true`)
        counts as blocking DESCRIBED, never as specified. A buffer named without its
        composition does not count."""
        if steps["blocking"]["outcome"] != 0 or not sb or sb.get("stated") is not True:
            return
        e = self.ev(sb.get("source_sentence"), "stain_buffer", f"{where}.stain_buffer")
        if e is None:
            return
        steps["blocking"] = {"step": "blocking", "outcome": 1, "provenance": "stain_buffer", "entries": [
            {"values": {"raw": sb.get("composition") or sb.get("raw")}, "evidence": [e],
             "provenance": "stain_buffer", "inferred_fields": []}]}

    # --- whole reply ---------------------------------------------------------------
    def protocols(self, data: dict) -> list[dict]:
        out = []
        steps_all = list(self.rule.steps) + INFO_STEPS
        for ai, app in enumerate(data.get("applications", [])):
            tech = app["app"]
            pid = f"P{ai + 1}"
            anchor = self.ev(app.get("anchor_sentence"), "anchor", f"{pid}.anchor")
            if anchor is None:
                self.dropped.append({"where": pid, "reason": "protocol_dropped_no_verified_anchor",
                                     "quote": app.get("anchor_sentence")})
                continue
            pt = (app.get("sample") or {}).get("prep_type") or {}
            prep_ev = self.ev(pt.get("source_sentence"), "prep_type", f"{pid}.prep_type") if pt.get("value") else None
            prep = pt.get("value") if prep_ev else None
            steps = {s: self.step_result(s, app.get(s), pid, tech) for s in steps_all}
            self.stain_buffer_as_blocking(steps, app.get("stain_buffer"), pid)
            outsourced = app.get("outsourced") or {}
            out_ev = self.ev(outsourced.get("source_sentence"), "outsourced", f"{pid}.outsourced") \
                if outsourced.get("stated") else None
            base = {
                "protocol_id": pid, "technique": tech, "label": None, "inherits_from": None,
                "anchor": anchor, "prep_type": {"value": prep, "evidence": prep_ev},
                "outsourced": {"kinds": outsourced.get("kind", []), "provider": outsourced.get("provider"),
                               "evidence": out_ev} if out_ev else None,
                "steps": steps,
            }
            out.append(base)
            for vi, var in enumerate(app.get("variants", [])):
                vid = f"{pid}.{vi + 1}"
                v_anchor = self.ev(var.get("anchor_sentence"), "anchor", f"{vid}.anchor") or anchor
                inh_ev = self.ev(var.get("inherits_sentence"), "inheritance", f"{vid}.inherits") \
                    if var.get("inherits_base") else None
                vsteps = {}
                for s in steps_all:
                    if inh_ev and steps[s]["outcome"] != 0:
                        inherited = copy.deepcopy(steps[s])
                        inherited["provenance"] = "inherited"
                        for r in inherited["entries"]:
                            r["evidence"].append(inh_ev)
                            r["provenance"] = "inherited"
                        vsteps[s] = inherited
                    else:
                        vsteps[s] = {"step": s, "outcome": 0, "provenance": None, "entries": []}
                for ds in var.get("differing_steps", []):
                    vsteps[ds["step"]] = self.step_result(ds["step"], ds, vid, tech)
                v_out = var.get("outsourced") or {}
                v_out_ev = self.ev(v_out.get("source_sentence"), "outsourced", f"{vid}.outsourced") \
                    if v_out.get("stated") else None
                out.append({**base, "protocol_id": vid, "label": var.get("label"), "inherits_from": pid,
                            "outsourced": {"kinds": v_out.get("kind", []), "provider": v_out.get("provider"),
                                           "evidence": v_out_ev} if v_out_ev else None,
                            "inherits_evidence": inh_ev, "anchor": v_anchor,
                            "prep_type": {"value": var.get("prep_type") or prep, "evidence": prep_ev},
                            "steps": vsteps})
        return out

    def antibodies(self, data: dict) -> list[dict]:
        out = []
        for i, a in enumerate(data.get("antibodies", [])):
            where = f"antibody[{i}]"
            evidence = None
            if a.get("source_sentence"):
                evidence = self.ev(a["source_sentence"], "antibody", where, legend_ok=True)
            elif self.table_row_ok(a.get("table_row")):
                evidence = {"role": "antibody", "table_row": a["table_row"], "verified": True}
            elif a.get("table_row"):
                self.dropped.append({"where": where, "reason": "table_row_tokens_not_in_text", "quote": a["table_row"]})
            if evidence is None:
                continue
            a = dict(a)
            if a.get("rrid") and a["rrid"] not in self.rrids:
                self.dropped.append({"where": f"{where}.rrid", "reason": "rrid_not_found_by_scan", "quote": a["rrid"]})
                a["rrid"] = None
            if a.get("catalogue") and not self.src.contains_verbatim(a["catalogue"]):
                self.dropped.append({"where": f"{where}.catalogue", "reason": "catalogue_not_verbatim", "quote": a["catalogue"]})
                a["catalogue"] = None
            a["dilution"] = self.dilution(a, where)
            a.pop("source_sentence", None)
            a.pop("table_row", None)
            a["evidence"] = evidence
            out.append(a)
        return out


    def dilution(self, a: dict, where: str) -> dict:
        """The amount as printed, parsed as the audit kit's ingest.py does: the segment naming
        this row's technique, else the one naming its target, else the whole raw. `counted` is
        the kit's `dilution_specified` (A-0105 item 5: one of the ten accepted forms)."""
        raw = (a.get("dilution") or {}).get("raw")
        if not raw:
            return {"stated": False, "counted": False}
        if not self.src.contains_verbatim(raw):
            self.dropped.append({"where": f"{where}.dilution", "reason": "dilution_not_verbatim", "quote": raw})
            return {"stated": False, "counted": False}
        parsed = (D.dilution_for_app(raw, a.get("app")) or D.dilution_for_target(raw, a.get("target"))
                  or D.to_dilution(raw))
        d = {"stated": True, "raw": raw, **{k: v for k, v in parsed.items() if v is not None}}
        d["counted"] = D.dilution_specified(d)
        return d


# --- detection named by a fluorescent label or a fluorescence microscope -----------------
# The human coding form (A-0031 decision 4) counts detection as stated when a "Fluorescent
# label or fluorescence microscope [is] named". The reader records detection only from a named
# readout in the protocol's own detection sentence, so an IF protocol whose secondaries are
# "Alexa Fluor 488 goat anti-rabbit", or whose section ends "imaged on a Zeiss LSM 980 confocal
# microscope", showed a possible gap that the human coding does not. Added 8 Dec 2026 after the
# blind-30 score; measured only on papers that score has not seen. HRP alone still names no
# readout (coding guide 5.3): only a fluorochrome conjugate or a fluorescence microscope counts.
_MICROSCOPE = re.compile(
    r"\b(?:confocal|epi-?fluorescen\w*|fluorescen\w*\s+(?:microscop\w*|imag\w*|scanner)|"
    r"(?:LSM|TCS\s*SP)\s*\d+|Opera\s+Phenix|Operetta|Axio\s*Scan|Vectra|Polaris)\b", re.I)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])|\n+")
_DETECTION_TECHS = {"WB", "IHC", "IF", "ICC"}
_MICROSCOPE_TECHS = {"IHC", "IF", "ICC"}


def _block_around(text: str, pos: int) -> str:
    """The '## heading' block of the document text that contains position pos."""
    start = text.rfind("\n## ", 0, pos)
    start = 0 if start < 0 else start + 1
    end = text.find("\n## ", pos)
    return text[start:end if end >= 0 else len(text)]


def fluorescent_detection(prots: list[dict], abs_: list[dict], asm: "Assembler") -> None:
    """Raise detection to specified (2), with its evidence, when the protocol's own reagents
    carry a fluorochrome, or (IF/IHC/ICC) its Methods block names a fluorescence microscope."""
    text = asm.src.text if hasattr(asm.src, "text") else asm.doc.text
    for p in prots:
        tech = p["technique"]
        det = p["steps"].get("detection")
        if tech not in _DETECTION_TECHS or det is None or det["outcome"] not in (0, 1):
            continue
        mine = [a for a in abs_ if a.get("app") == tech and a.get("role") in ("primary", "secondary")]
        secs = [a for a in mine if a.get("role") == "secondary"]
        pool = secs or [a for a in mine if a.get("role") == "primary"]
        # Mixed readouts (an HRP and an Alexa secondary in one technique) settle nothing.
        conj = {a.get("conjugate_type") for a in pool if a.get("conjugate_type")}
        fluor = [a for a in pool if a.get("conjugate_type") == "fluorochrome" and a.get("evidence")] \
            if conj == {"fluorochrome"} else []
        entry = None
        if fluor:
            a = fluor[0]
            ev = dict(a["evidence"], role="value")
            entry = {"values": {"value": "near_infrared" if re.search(r"IRDye|LI-?COR", a.get("conjugate") or "", re.I)
                                else "fluorescent", "raw": a.get("conjugate")},
                     "evidence": [ev], "provenance": "fluorochrome_conjugate", "inferred_fields": []}
        elif tech in _MICROSCOPE_TECHS and p.get("anchor") and p["anchor"].get("start") is not None:
            block = _block_around(text, p["anchor"]["start"])
            for sent in _SENTENCE_SPLIT.split(block):
                sent = sent.strip()
                if sent and _MICROSCOPE.search(sent):
                    ev = asm.ev(sent, "value", f"{p['protocol_id']}.detection.microscope")
                    if ev:
                        entry = {"values": {"value": "fluorescent", "raw": _MICROSCOPE.search(sent).group(0)},
                                 "evidence": [ev], "provenance": "fluorescence_microscope", "inferred_fields": []}
                        break
        if entry:
            p["steps"]["detection"] = {"step": "detection", "outcome": 2, "provenance": entry["provenance"],
                                       "entries": det["entries"] + [entry]}


def _scored_primary(a: dict, rule: Rule) -> bool:
    excluded = set(rule.raw.get("scored_primary", {}).get("exclude_conjugate_type") or [])
    return (a["role"] == "primary" and (a.get("reagent_class") or "antibody") == "antibody"
            and a.get("conjugate_type") not in excluded)


def _antibody_findings(abs_: list[dict], rule: Rule, asm: "Assembler", start: int) -> list[dict]:
    """Per scored primary: not identified (the rule file's `primary_identified`: RRID, or
    supplier and catalogue number), and no amount in an accepted form (A-0105 item 5)."""
    out = []
    for i, a in enumerate(abs_):
        if not _scored_primary(a, rule):
            continue
        name = a.get("target") or "target not stated"
        aid = f"Ab{i + 1}"
        checks = []
        ab = Antibody(a["role"], a.get("app"), a.get("conjugate_type"), a.get("rrid"), a.get("vendor"),
                      a.get("catalogue"))
        if not _identified(rule, ab):
            have = [w for w, k in (("supplier", "vendor"), ("catalogue number", "catalogue")) if a.get(k)]
            what = "no RRID, and no supplier with catalogue number" + (f" (only the {have[0]} is given)" if have else "")
            checks.append(("identified", "antibody_not_identified", f"this primary antibody is not identified: {what}"))
        d = a["dilution"]
        if not d["counted"]:
            if d.get("titrated_not_reported"):
                what = "the text says it was titrated or used as recommended, without the amount"
            elif d["stated"]:
                what = "an amount is mentioned but not in an accepted form"
            else:
                what = "no dilution or amount found"
            checks.append(("dilution", "dilution_not_counted", f"amount of this primary antibody: {what}"))
        for item, kind, what in checks:
            measured = f"antibody.{item}" in asm.claims
            out.append({
                "id": f"F{start + len(out) + 1}", "protocol_id": aid, "technique": a.get("app"),
                "step": None, "antibody": aid, "target": name, "kind": kind,
                "claim_level": "measured" if measured else "unmeasured",
                "message": f"{'Missing' if measured else 'Possible gap'}: {what} ({name}).",
                "evidence": [a["evidence"]],
                "question": asm.questions.get(f"antibody_{item}"),
            })
    return out


def _trigger(prot: dict, step: str, because: str | None, abs_: list[dict]) -> dict | None:
    if step == "retrieval":
        return prot["prep_type"]["evidence"]
    if step == "secondary_incubation" and because and "primary" in because:
        for a in abs_:
            if a["role"] == "primary" and a.get("app") == prot["technique"] \
                    and a.get("conjugate_type") in (None, "biotin"):
                return {**a["evidence"], "role": "trigger"}
    return None


def assemble(reply_data: dict, doc: Document, rrids: list[str], model_key: str,
             rule: Rule | None = None) -> dict:
    asm = Assembler(doc, rrids, rule, model_key)
    reply_data = normalise_reply(reply_data, problems=asm.dropped)
    prots = asm.protocols(reply_data)
    abs_ = asm.antibodies(reply_data)
    fluorescent_detection(prots, abs_, asm)
    rule = asm.rule

    sample_map = asm.fields["sample_from_prep_type"]
    paper = Paper(
        "input",
        [Protocol(p["protocol_id"], p["technique"], p["prep_type"]["value"],
                  sample_map.get(p["prep_type"]["value"]) if p["prep_type"]["value"] else None,
                  {s: p["steps"][s]["outcome"] for s in rule.steps})
         for p in prots],
        [Antibody(a["role"], a.get("app"), a.get("conjugate_type"), a.get("rrid"), a.get("vendor"),
                  a.get("catalogue"), a.get("reagent_class") or "antibody", a.get("conjugate"),
                  a.get("target"))
         for a in abs_],
    )
    res = evaluate_paper(paper, rule)

    findings, info = [], []
    for p, pr in zip(prots, res.protocols):
        for sr in pr.steps:
            st = p["steps"][sr.step]
            st.update({"applicable": sr.applicable, "essential": sr.essential,
                       "essential_because": sr.essential_because,
                       "rule_result": None if not sr.applicable else ("pass" if sr.passes["main"] else "possible_gap"),
                       "sensitivities": {k: v for k, v in sr.passes.items() if k != "main"}})
            if not sr.applicable or sr.passes["main"]:
                continue
            item = f"{p['technique']}.{sr.step}"
            measured = item in asm.claims
            named_only = st["outcome"] == 1
            word = "Missing" if measured and not named_only else "Possible gap"
            what = (f"{sr.step.replace('_', ' ')} is mentioned without any detail" if named_only
                    else f"no {sr.step.replace('_', ' ')} found")
            if st.get("provenance") == "stain_buffer":
                what = "the only blocking stated is protein in the staining buffer, with no blocking step described"
            evidence = [p["anchor"]]
            trig = _trigger(p, sr.step, sr.essential_because, abs_)
            if trig:
                evidence.append(trig)
            evidence += [e for r in st["entries"] for e in r["evidence"]]
            seen, unique = set(), []
            for e in evidence:  # one sentence can be anchor and trigger at once; show it once
                k = e.get("quote") or e.get("table_row")
                if k not in seen:
                    seen.add(k)
                    unique.append(e)
            evidence = unique
            findings.append({
                "id": f"F{len(findings) + 1}", "protocol_id": p["protocol_id"], "technique": p["technique"],
                "step": sr.step, "kind": "named_only" if named_only else "possible_gap",
                "claim_level": "measured" if measured else "unmeasured",
                "message": f"{word}: {what} for this {p['technique']} protocol"
                           + (f" ({sr.essential_because})" if sr.essential_because else "") + ".",
                "evidence": evidence,
                "question": asm.questions.get(sr.step),
            })
        info += _information(p, asm, rule)
    findings += _antibody_findings(abs_, rule, asm, len(findings))

    return {
        "schema": RESULT_SCHEMA,
        "engine_version": __version__,
        "rule_id": rule.rule_id,
        "input": {"sha256": hashlib.sha256(doc.text.encode()).hexdigest(), "chars": len(doc.text),
                  "source_kind": doc.source_kind,
                  "supplements_referenced": doc.supplements_referenced},
        "wording": "possible gaps",
        "protocols": prots,
        "antibodies": abs_,
        "findings": findings,
        "also_worth_stating": info,
        "fully_reproducible": {"all_primaries_identified": res.all_primaries_identified,
                               "all_protocols_complete": res.all_protocols_complete(),
                               "note": "Reading of the completeness rule on this text; not a measured claim."},
        "protocol_citation": reply_data.get("protocol_citation"),
        "dropped": asm.dropped,
        "notes": list(doc.notes) + [n for n in reply_data.get("notes", [])],
    }


def _information(p: dict, asm: Assembler, rule: Rule) -> list[dict]:
    """The three conditional steps, as information only (never a gap, never in the verdict)."""
    cfg = rule.raw.get("information_only", {})
    det = {e["values"].get("value") for e in p["steps"]["detection"]["entries"]}
    out = []
    for step, c in cfg.items():
        if p["steps"][step]["outcome"] != 0:
            continue
        hit = False
        if "when_detection_in" in c and det & set(c["when_detection_in"]):
            hit = "prep_type_in" not in c or p["prep_type"]["value"] in c["prep_type_in"]
        if hit:
            out.append({"protocol_id": p["protocol_id"], "step": step,
                        "message": f"Also worth stating: no {step.replace('_', ' ')} found.",
                        "evidence": [p["anchor"]], "question": asm.questions.get(step)})
    return out
