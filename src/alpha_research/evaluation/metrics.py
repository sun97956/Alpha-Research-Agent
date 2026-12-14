"""Deterministic cross-sectional factor metrics.

Metric computation is pure Python/pandas/numpy and is intentionally separate
from all agent reasoning and candidate-selection decisions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class EvaluationSummary:
    start_date: str | None
    end_date: str | None
    n_valid_days: int
    mean_rank_ic: float | None
    rank_ic_std: float | None
    icir: float | None
    directional_icir: float | None
    hac_tstat: float | None
    hac_lags: int
    positive_ic_day_rate: float | None
    directional_mean_rank_ic: float | None
    directional_positive_ic_day_rate: float | None
    mean_cross_section_size: float | None
    coverage: float | None
    expected_direction: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _align_frames(
    factor: pd.DataFrame,
    forward_returns: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not isinstance(factor, pd.DataFrame) or not isinstance(forward_returns, pd.DataFrame):
        raise TypeError("factor and forward_returns must both be pandas DataFrames")
    common_dates = factor.index.intersection(forward_returns.index).sort_values()
    common_assets = factor.columns.intersection(forward_returns.columns)
    if len(common_dates) == 0 or len(common_assets) == 0:
        raise ValueError("factor and forward_returns have no common dates/assets")
    return (
        factor.reindex(index=common_dates, columns=common_assets),
        forward_returns.reindex(index=common_dates, columns=common_assets),
    )


def daily_rank_ic(
    factor: pd.DataFrame,
    forward_returns: pd.DataFrame,
    min_cross_section: int = 30,
) -> pd.Series:
    """Calculate daily Spearman correlation using average cross-sectional ranks.

    The implementation matches the V1 evaluator's Rank IC definition while
    returning NaN for dates with too few observations or a constant vector.
    """
    if min_cross_section < 2:
        raise ValueError("min_cross_section must be at least 2")
    x, y = _align_frames(factor, forward_returns)
    mask = x.notna() & y.notna()
    n = mask.sum(axis=1).astype(float)

    x_rank = x.where(mask).rank(axis=1, method="average")
    y_rank = y.where(mask).rank(axis=1, method="average")
    x_rank = x_rank.fillna(0.0)
    y_rank = y_rank.fillna(0.0)

    sum_x = x_rank.sum(axis=1)
    sum_y = y_rank.sum(axis=1)
    sum_xx = x_rank.pow(2).sum(axis=1)
    sum_yy = y_rank.pow(2).sum(axis=1)
    sum_xy = (x_rank * y_rank).sum(axis=1)

    safe_n = n.replace(0, np.nan)
    covariance = sum_xy - sum_x * sum_y / safe_n
    variance_x = sum_xx - sum_x.pow(2) / safe_n
    variance_y = sum_yy - sum_y.pow(2) / safe_n
    denominator = np.sqrt(variance_x * variance_y)

    result = (covariance / denominator).where(
        (n >= min_cross_section) & (variance_x > 0) & (variance_y > 0)
    )
    result.name = "rank_ic"
    return result


def newey_west_mean_tstat(
    values: pd.Series | np.ndarray,
    max_lags: int = 20,
) -> float | None:
    """Newey-West HAC t-statistic for the mean of a time series.

    Uses a Bartlett kernel and the finite-sample time-series average
    autocovariance convention. Missing values are removed before estimation.
    """
    if max_lags < 0:
        raise ValueError("max_lags cannot be negative")
    series = pd.Series(values, dtype="float64").replace([np.inf, -np.inf], np.nan).dropna()
    y = series.to_numpy(dtype=np.float64)
    n = y.size
    if n < 2:
        return None

    mean = float(y.mean())
    residual = y - mean
    lag_count = min(max_lags, n - 1)

    long_run_variance = float(np.dot(residual, residual) / n)
    for lag in range(1, lag_count + 1):
        weight = 1.0 - lag / (lag_count + 1.0)
        autocovariance = float(np.dot(residual[lag:], residual[:-lag]) / n)
        long_run_variance += 2.0 * weight * autocovariance

    if not np.isfinite(long_run_variance) or long_run_variance <= 0:
        return None
    standard_error = np.sqrt(long_run_variance / n)
    if not np.isfinite(standard_error) or standard_error <= 0:
        return None
    return float(mean / standard_error)


def evaluate_factor(
    factor: pd.DataFrame,
    forward_returns: pd.DataFrame,
    universe_close: pd.DataFrame | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    min_cross_section: int = 30,
    hac_lags: int = 20,
    expected_direction: int = 1,
) -> EvaluationSummary:
    """Evaluate a factor on a signal-date interval.

    universe_close is the membership-masked close panel and supplies the
    eligible signal universe for coverage. forward_returns should be generated
    from unmasked raw close prices so future membership does not determine
    target availability.
    """
    if expected_direction not in (-1, 1):
        raise ValueError("expected_direction must be -1 or +1")

    x, y = _align_frames(factor, forward_returns)
    if start_date is not None:
        keep = x.index >= pd.Timestamp(start_date)
        x, y = x.loc[keep], y.loc[keep]
    if end_date is not None:
        keep = x.index <= pd.Timestamp(end_date)
        x, y = x.loc[keep], y.loc[keep]
    if x.empty:
        raise ValueError("no factor observations remain inside the requested date range")

    ic = daily_rank_ic(x, y, min_cross_section=min_cross_section).dropna()
    count = int(ic.size)
    mean_ic = float(ic.mean()) if count else None
    std_ic = float(ic.std(ddof=1)) if count >= 2 else None
    icir = (
        float(mean_ic / std_ic)
        if mean_ic is not None and std_ic is not None and std_ic > 0
        else None
    )
    positive_rate = float((ic > 0).mean()) if count else None
    directional_ic = ic * expected_direction
    directional_mean = float(directional_ic.mean()) if count else None
    directional_positive_rate = (
        float((directional_ic > 0).mean()) if count else None
    )

    valid_counts = (x.notna() & y.notna()).sum(axis=1)
    valid_counts = valid_counts.loc[ic.index]
    mean_n = float(valid_counts.mean()) if count else None

    coverage = None
    if universe_close is not None:
        universe = universe_close.reindex(index=x.index, columns=x.columns).notna()
        eligible = int(universe.to_numpy().sum())
        observed = int((x.notna() & universe).to_numpy().sum())
        coverage = float(observed / eligible) if eligible else None

    return EvaluationSummary(
        start_date=str(ic.index.min().date()) if count else None,
        end_date=str(ic.index.max().date()) if count else None,
        n_valid_days=count,
        mean_rank_ic=mean_ic,
        rank_ic_std=std_ic,
        icir=icir,
        directional_icir=(icir * expected_direction) if icir is not None else None,
        hac_tstat=newey_west_mean_tstat(ic, max_lags=hac_lags),
        hac_lags=hac_lags,
        positive_ic_day_rate=positive_rate,
        directional_mean_rank_ic=directional_mean,
        directional_positive_ic_day_rate=directional_positive_rate,
        mean_cross_section_size=mean_n,
        coverage=coverage,
        expected_direction=expected_direction,
    )
