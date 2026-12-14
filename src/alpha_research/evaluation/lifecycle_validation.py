"""Bridge deterministic validation metrics into the factor lifecycle state machine."""
from __future__ import annotations

from collections.abc import Iterable

from alpha_research.evaluation.metrics import EvaluationSummary
from alpha_research.factor.lifecycle import (
    FactorLifecycleRecord,
    LifecyclePolicy,
    OOSObservation,
    apply_oos_observation,
)


def observation_from_summary(
    period_id: str,
    period_start: str,
    period_end: str,
    summary: EvaluationSummary,
    expected_direction: int,
) -> OOSObservation | None:
    """Convert one annual evaluation summary into direction-adjusted OOS evidence.

    The lifecycle stores evidence in the factor's predeclared direction. A
    block with no valid Rank IC days is not an observation and is skipped.
    """
    if expected_direction not in (-1, 1):
        raise ValueError("expected_direction must be -1 or +1")
    if summary.n_valid_days <= 0:
        return None

    mean_ic = summary.directional_mean_rank_ic
    hac_t = summary.hac_tstat
    positive_ratio = summary.directional_positive_ic_day_rate
    coverage = summary.coverage

    return OOSObservation(
        period_id=period_id,
        period_start=period_start,
        period_end=period_end,
        mean_rank_ic=float(mean_ic or 0.0),
        hac_t_stat=float((hac_t or 0.0) * expected_direction),
        positive_day_ratio=float(positive_ratio or 0.0),
        coverage=float(coverage or 0.0),
        trading_days=int(summary.n_valid_days),
    )


def append_validation_observations(
    record: FactorLifecycleRecord,
    periods: Iterable[tuple[str, str, str, EvaluationSummary]],
    policy: LifecyclePolicy | None = None,
) -> tuple[FactorLifecycleRecord, tuple[str, ...]]:
    """Append validation blocks, allowing exact idempotent replays.

    Re-running the same frozen validation against the same source record is
    safe. Reusing a period ID with changed metrics is rejected rather than
    silently rewriting the evidence history.
    """
    updated = record
    skipped: list[str] = []
    for period_id, period_start, period_end, summary in periods:
        observation = observation_from_summary(
            period_id=period_id,
            period_start=period_start,
            period_end=period_end,
            summary=summary,
            expected_direction=updated.expected_direction,
        )
        if observation is None:
            skipped.append(period_id)
            continue

        existing = next(
            (item for item in updated.observations if item.period_id == period_id),
            None,
        )
        if existing is not None:
            if existing != observation:
                raise ValueError(
                    f"period {period_id} already exists with different OOS metrics"
                )
            skipped.append(period_id)
            continue

        updated = apply_oos_observation(updated, observation, policy)
    return updated, tuple(skipped)
