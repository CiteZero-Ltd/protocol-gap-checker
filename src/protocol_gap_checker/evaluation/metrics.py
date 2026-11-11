# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Plain arithmetic, no dependencies. Tested on hand-worked toy numbers."""

from __future__ import annotations

import math
from collections import Counter

Z95 = 1.959963984540054


def wilson_interval(successes: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """Wilson score interval for a proportion. None when n == 0."""
    if n == 0:
        return None
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def cohen_kappa(a: list, b: list) -> float | None:
    """Cohen's kappa for two raters over the same cases.

    None when there are no cases, or when chance agreement is 1 (both raters used one
    and the same category throughout), where kappa is undefined.
    """
    if len(a) != len(b):
        raise ValueError("raters must rate the same cases")
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if pe >= 1.0:
        return None
    return (po - pe) / (1 - pe)


def confusion(pairs: list[tuple[bool, bool]]) -> dict:
    """pairs of (engine_says_positive, truth_positive)."""
    tp = sum(1 for e, t in pairs if e and t)
    fp = sum(1 for e, t in pairs if e and not t)
    fn = sum(1 for e, t in pairs if not e and t)
    tn = sum(1 for e, t in pairs if not e and not t)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    ci = wilson_interval(tp, tp + fp)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "n": len(pairs),
            "precision": precision, "precision_ci95": list(ci) if ci else None, "recall": recall}
