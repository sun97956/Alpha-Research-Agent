"""Deterministic utilities for matched-factor experimental comparisons."""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any


def eligible_validation_rows(
    rows: Iterable[dict[str, Any]],
    min_valid_days: int = 60,
    min_coverage: float = 0.80,
) -> list[dict[str, Any]]:
    """Keep factors with sufficient validation observations and finite IC."""
    if min_valid_days < 1:
        raise ValueError("min_valid_days must be positive")
    if not 0.0 <= min_coverage <= 1.0:
        raise ValueError("min_coverage must be in [0, 1]")

    eligible: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in rows:
        factor_id = row.get("factor_id")
        if not isinstance(factor_id, str) or not factor_id.strip():
            raise ValueError("each validation row must contain a non-empty factor_id")
        if factor_id in seen_ids:
            raise ValueError(f"duplicate validation factor_id: {factor_id}")
        seen_ids.add(factor_id)

        days = row.get("n_valid_days")
        coverage = row.get("coverage")
        mean_ic = row.get("directional_mean_rank_ic")
        if (
            isinstance(days, bool)
            or not isinstance(days, int)
            or days < min_valid_days
        ):
            continue
        if (
            isinstance(coverage, bool)
            or not isinstance(coverage, (int, float))
            or not math.isfinite(float(coverage))
            or float(coverage) < min_coverage
        ):
            continue
        if (
            isinstance(mean_ic, bool)
            or not isinstance(mean_ic, (int, float))
            or not math.isfinite(float(mean_ic))
        ):
            continue
        eligible.append(row)
    return eligible


def select_matched_factor_ids(
    rows: Iterable[dict[str, Any]],
    matched_count: int,
    min_valid_days: int = 60,
    min_coverage: float = 0.80,
) -> tuple[str, ...]:
    """Select top factors by validation-period directional mean Rank IC.

    Sorting is deterministic: descending validation IC, then ascending
    factor ID. The function accepts validation rows only; callers must not
    pass final test-period metrics.
    """
    if matched_count < 1:
        raise ValueError("matched_count must be positive")
    eligible = eligible_validation_rows(
        rows,
        min_valid_days=min_valid_days,
        min_coverage=min_coverage,
    )
    if len(eligible) < matched_count:
        raise ValueError(
            f"requested {matched_count} matched factors but only "
            f"{len(eligible)} passed validation coverage/day requirements"
        )
    ranked = sorted(
        eligible,
        key=lambda row: (
            -float(row["directional_mean_rank_ic"]),
            str(row["factor_id"]),
        ),
    )
    return tuple(str(row["factor_id"]) for row in ranked[:matched_count])
