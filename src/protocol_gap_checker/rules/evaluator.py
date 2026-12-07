# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Applies a completeness rule file (config/rules/*.yaml) to a paper.

Everything the rule asks of a protocol comes from the YAML file. This module only knows
how to read the keys that file uses; it holds no rule of its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import target_class
from .model import NAMED_ONLY, NOT_STATED, SPECIFIED, STATED_NOT_DONE, Antibody, Paper, Protocol

DEFAULT_RULE = "completeness-2026-12-07.yaml"


def _config_dir() -> Path:
    here = Path(__file__).resolve()
    source_tree = here.parents[3] / "config"  # running from a checkout
    if source_tree.is_dir():
        return source_tree
    return here.parents[1] / "_config"  # installed wheel


def _as_list(x: Any) -> list:
    if x is None:
        return []
    return list(x) if isinstance(x, (list, tuple, set)) else [x]


@dataclass(frozen=True)
class Rule:
    rule_id: str
    raw: dict

    @property
    def steps(self) -> list[str]:
        return list(self.raw["steps"])


def load_rule(path: str | Path | None = None) -> Rule:
    p = Path(path) if path else _config_dir() / "rules" / DEFAULT_RULE
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    for key in ("rule_id", "steps", "applicable", "essential", "pass_rule"):
        if key not in raw:
            raise ValueError(f"{p}: rule file has no '{key}'")
    unknown = set(_as_list(raw.get("techniques"))) ^ set(raw["applicable"])
    if unknown:
        raise ValueError(f"{p}: techniques and applicable disagree on {sorted(unknown)}")
    return Rule(rule_id=raw["rule_id"], raw=raw)


@dataclass
class StepResult:
    step: str
    applicable: bool
    outcome: int | None  # None when not applicable
    essential: bool = False
    essential_because: str | None = None
    passes: dict[str, bool] = field(default_factory=dict)  # reading -> pass


@dataclass
class ProtocolResult:
    protocol_id: str
    technique: str
    steps: list[StepResult]

    def complete(self, reading: str = "main") -> bool:
        return all(s.passes[reading] for s in self.steps if s.applicable)


@dataclass
class PaperResult:
    paper_id: str
    rule_id: str
    protocols: list[ProtocolResult]
    all_primaries_identified: bool

    def all_protocols_complete(self, reading: str = "main") -> bool:
        return all(p.complete(reading) for p in self.protocols)

    def fully_reproducible(self, reading: str = "main") -> bool:
        return self.all_primaries_identified and self.all_protocols_complete(reading)


class _Ctx:
    """Facts about one paper that conditional rules look up."""

    def __init__(self, rule: Rule, paper: Paper):
        self.rule = rule
        excluded = set(_as_list(rule.raw.get("scored_primary", {}).get("exclude_conjugate_type")))
        self.scored_primaries = [
            a for a in paper.antibodies
            if a.role == "primary" and a.reagent_class == "antibody" and a.conjugate_type not in excluded
        ]
        self.antibodies = [a for a in paper.antibodies if a.reagent_class == "antibody"]
        self.reagents = paper.antibodies

    def primaries(self, technique: str) -> list[Antibody]:
        return [a for a in self.scored_primaries if a.technique == technique]

    def secondaries(self, technique: str) -> list[Antibody]:
        return [a for a in self.antibodies if a.role == "secondary" and a.technique == technique]

    def direct_detection(self, technique: str) -> bool:
        """As the audit kit's normalize.py `direct_detection`: every non-blocking reagent of this
        technique, of any class; no secondary among them; at least one primary; and every primary
        names a conjugate. No reagents for the technique: not direct."""
        pool = [a for a in self.reagents if a.technique == technique and a.role != "blocking"]
        if not pool or any(a.role == "secondary" for a in pool):
            return False
        prims = [a for a in pool if a.role == "primary"]
        return bool(prims) and all(a.conjugate_type or a.conjugate for a in prims)


    def surface_only_panel(self, technique: str) -> bool:
        """As the kit's target_class.application_class returning 'not_needed': the primaries of
        this technique (of every reagent, when none names the technique) are all surface
        epitopes. Any intracellular, either-way or unclassified target keeps the step."""
        mine = [a for a in self.reagents if a.technique == technique]
        pool = [a for a in (mine or self.reagents) if a.role == "primary"]
        if not pool:
            return False
        kinds = {target_class.classify(a.target or "")[0] for a in pool}
        return kinds == {"surface"}


def _outcome(protocol: Protocol, step: str, rule: Rule) -> int:
    v = protocol.outcomes.get(step, NOT_STATED)
    if v == STATED_NOT_DONE:
        return int(rule.raw.get("stated_not_done_counts_as", SPECIFIED))
    v = int(v)
    if v not in (NOT_STATED, NAMED_ONLY, SPECIFIED):
        raise ValueError(f"{protocol.protocol_id}/{step}: outcome {v!r} is not 0, 1, 2 or X")
    return v


def _applicable(rule: Rule, ctx: _Ctx, protocol: Protocol, step: str) -> bool:
    t = protocol.technique
    if step not in rule.raw["applicable"].get(t, []):
        return False
    for cond in rule.raw.get("applicable_only_when", []):
        if t not in _as_list(cond["technique"]) or step not in cond["steps"]:
            continue
        if "sample_in" in cond and protocol.sample not in cond["sample_in"]:
            return False
        if cond.get("unless") == "direct_detection" and ctx.direct_detection(t):
            return False
        if cond.get("unless") == "surface_only_panel" and ctx.surface_only_panel(t):
            return False
        if cond.get("unless") == "all_primaries_directly_labelled_and_no_secondary":
            prims = ctx.primaries(t)
            needs_secondary = {None, "biotin"}
            directly_labelled = bool(prims) and all(a.conjugate_type not in needs_secondary for a in prims)
            no_secondary = not ctx.secondaries(t) and _outcome(protocol, step, rule) == NOT_STATED
            if directly_labelled and no_secondary:
                return False
    return True


def _essential(rule: Rule, ctx: _Ctx, protocol: Protocol, step: str) -> tuple[bool, str | None]:
    t = protocol.technique
    cond = rule.raw.get("conditional_essential", {}).get(step)
    if cond is None:
        if step in rule.raw["essential"].get(t, []):
            return True, f"essential for every {t} protocol"
        return False, None

    if step == "secondary_incubation":
        if t in cond:  # technique-specific branch, e.g. FACS (paper scope)
            c = cond[t]
            if c.get("any_secondary_for_technique") and ctx.secondaries(t):
                return True, f"the paper lists a secondary reagent for {t}"
            types = set(_as_list(c.get("any_scored_primary_with_conjugate_type_in")))
            hit = [a for a in ctx.primaries(t) if a.conjugate_type in types]
            if hit:
                return True, f"a {t} primary is {hit[0].conjugate_type or 'unconjugated'}"
            return False, None
        c = cond["other_techniques"]
        if c.get("any_secondary_for_technique") and ctx.secondaries(t):
            return True, f"the paper lists a secondary antibody for {t}"
        prims = ctx.primaries(t)
        if not prims:
            return bool(c.get("when_no_primaries_recorded", True)), (
                f"no {t} primary recorded; the rule assumes a secondary is needed"
                if c.get("when_no_primaries_recorded", True) else None)
        types = set(_as_list(c.get("any_scored_primary_with_conjugate_type_in")))
        hit = [a for a in prims if a.conjugate_type in types]
        if hit:
            label = "unconjugated (no conjugate stated)" if hit[0].conjugate_type is None else "biotin-conjugated"
            return True, f"a {t} primary is {label}"
        return False, None

    if step == "retrieval":
        if t in cond.get("techniques", []) and protocol.prep_type in cond.get("prep_type_in", []):
            return True, f"{t} on {protocol.prep_type}"
        return False, None

    raise ValueError(f"rule file: no evaluator for conditional_essential '{step}'")


def _pass(rule: Rule, step: str, outcome: int, essential: bool, reading: str) -> bool:
    kind = "washes" if step == "washes" else ("essential" if essential else "other")
    # A reading (sensitivity) may override the pass mode of any of the three kinds.
    override = rule.raw.get("sensitivities", {}).get(reading, {}).get(kind)
    mode = override or rule.raw["pass_rule"][kind]
    if mode == "specified":
        return outcome == SPECIFIED
    if mode == "described":
        return outcome >= NAMED_ONLY
    if mode == "not_named_only":
        return outcome != NAMED_ONLY
    if mode == "not_scored":
        return True
    raise ValueError(f"rule file: unknown pass mode '{mode}'")


def _identified(rule: Rule, a: Antibody) -> bool:
    for option in rule.raw.get("primary_identified", {}).get("any_of", []):
        fields = _as_list(option)
        if all(getattr(a, f) for f in fields):
            return True
    return False


def evaluate_paper(paper: Paper, rule: Rule | None = None) -> PaperResult:
    rule = rule or load_rule()
    ctx = _Ctx(rule, paper)
    readings = ["main", *rule.raw.get("sensitivities", {}).keys()]
    out = []
    for prot in paper.protocols:
        if prot.technique not in rule.raw["applicable"]:
            raise ValueError(f"{prot.protocol_id}: technique {prot.technique!r} not in rule file")
        steps = []
        for step in rule.steps:
            if not _applicable(rule, ctx, prot, step):
                steps.append(StepResult(step, applicable=False, outcome=None,
                                        passes={r: True for r in readings}))
                continue
            o = _outcome(prot, step, rule)
            ess, why = _essential(rule, ctx, prot, step)
            steps.append(StepResult(step, True, o, ess, why,
                                    {r: _pass(rule, step, o, ess, r) for r in readings}))
        out.append(ProtocolResult(prot.protocol_id, prot.technique, steps))
    identified = all(_identified(rule, a) for a in ctx.scored_primaries)
    return PaperResult(paper.paper_id, rule.rule_id, out, identified)
