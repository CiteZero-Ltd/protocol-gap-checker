# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The minimum a rule needs to know about a paper. Built by the engine from the
model's verified extraction, or by the evaluation harness from human coding."""

from __future__ import annotations

from dataclasses import dataclass, field

# Step outcomes, as in the analysis files and the human coding guide.
NOT_STATED, NAMED_ONLY, SPECIFIED = 0, 1, 2
STATED_NOT_DONE = "X"  # "no blocking step was used"; the rule config says how it counts


@dataclass(frozen=True)
class Antibody:
    role: str  # primary | secondary | blocking
    technique: str | None  # WB | IHC | IF | ICC | FACS, or None when the paper does not say
    conjugate_type: str | None = None  # fluorochrome | metal | enzyme | biotin | oligo | other | None
    rrid: str | None = None
    vendor: str | None = None
    catalogue: str | None = None
    # antibody | streptavidin | multimer | ... (prompt's reagent_class). Only `antibody` rows
    # count as primaries or secondaries (ruling 38, A-0136 item 2 point 4); every non-blocking
    # row counts when deciding whether detection is direct.
    reagent_class: str = "antibody"
    conjugate: str | None = None  # the conjugate as named, when given
    target: str | None = None  # as printed; decides whether permeabilisation applies


@dataclass
class Protocol:
    protocol_id: str
    technique: str
    prep_type: str | None = None  # v15 vocabulary: ffpe, frozen_fixed, cultured_cells, ...
    sample: str | None = None  # coding-guide vocabulary: tissue_slices, cultured_cells, ...
    # step name -> 0 | 1 | 2 | "X". A step absent from the dict is 0 (not stated).
    outcomes: dict[str, int | str] = field(default_factory=dict)


@dataclass
class Paper:
    paper_id: str
    protocols: list[Protocol]
    antibodies: list[Antibody] = field(default_factory=list)
