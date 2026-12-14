import numpy as np
import pandas as pd
import pytest

from alpha_research.evaluation.labels import make_forward_returns
from alpha_research.evaluation.metrics import (
    daily_rank_ic,
    evaluate_factor,
    newey_west_mean_tstat,
)


def test_forward_return_uses_next_close_as_entry():
    dates = pd.date_range("2020-01-01", periods=5, freq="B")
    close = pd.DataFrame({"A": [100, 101, 102, 110, 120]}, index=dates)
    target = make_forward_returns(close, horizon=2)
    assert target.iloc[0, 0] == pytest.approx(110 / 101 - 1)
    assert pd.isna(target.iloc[-2:, 0]).all()


def test_daily_rank_ic_perfect_positive_ordering():
    dates = pd.date_range("2020-01-01", periods=3, freq="B")
    assets = [f"S{i:02d}" for i in range(40)]
    base = np.arange(40, dtype=float)
    factor = pd.DataFrame(np.tile(base, (3, 1)), index=dates, columns=assets)
    target = factor * 0.01
    ic = daily_rank_ic(factor, target, min_cross_section=30)
    assert np.allclose(ic.to_numpy(), 1.0)


def test_daily_rank_ic_rejects_small_cross_section():
    dates = pd.date_range("2020-01-01", periods=1, freq="B")
    factor = pd.DataFrame([[1.0, 2.0, 3.0]], index=dates)
    target = pd.DataFrame([[3.0, 2.0, 1.0]], index=dates)
    assert daily_rank_ic(factor, target, min_cross_section=4).isna().all()


def test_hac_tstat_is_finite_for_nonconstant_series():
    values = pd.Series(np.sin(np.arange(200) / 7.0) * 0.01 + 0.002)
    result = newey_west_mean_tstat(values, max_lags=20)
    assert result is not None
    assert np.isfinite(result)


def test_evaluate_factor_reports_direction_adjusted_metrics_and_coverage():
    dates = pd.date_range("2020-01-01", periods=4, freq="B")
    assets = [f"S{i:02d}" for i in range(40)]
    values = np.tile(np.arange(40, dtype=float), (4, 1))
    factor = pd.DataFrame(values, index=dates, columns=assets)
    target = pd.DataFrame(-values, index=dates, columns=assets)
    universe = pd.DataFrame(100.0, index=dates, columns=assets)

    result = evaluate_factor(
        factor,
        target,
        universe_close=universe,
        min_cross_section=30,
        expected_direction=-1,
    )
    assert result.mean_rank_ic == pytest.approx(-1.0)
    assert result.directional_mean_rank_ic == pytest.approx(1.0)
    assert result.directional_positive_ic_day_rate == pytest.approx(1.0)
    assert result.coverage == pytest.approx(1.0)
