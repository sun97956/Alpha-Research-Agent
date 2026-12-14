import numpy as np
import pandas as pd

from alpha_research.evaluation.context import EvaluationContext
from alpha_research.evaluation.labels import make_forward_returns
from alpha_research.evaluation.lightgbm import (
    LightGBMConfig,
    build_factor_feature_panel,
    run_lightgbm_evaluation,
)


def make_context():
    dates = pd.bdate_range("2012-08-01", "2013-06-15")
    assets = [f"S{i:02d}" for i in range(20)]
    rng = np.random.default_rng(7)
    shocks = rng.normal(0.0002, 0.01, size=(len(dates), len(assets)))
    close_values = 50.0 * np.exp(np.cumsum(shocks, axis=0))
    raw_close = pd.DataFrame(close_values, index=dates, columns=assets)

    # The first 15 assets are the point-in-time universe in this synthetic fixture.
    universe_close = raw_close.copy()
    universe_close.loc[:, assets[15:]] = np.nan
    wide = {"close": universe_close}
    forward_returns = make_forward_returns(raw_close, horizon=2)
    return EvaluationContext(
        data_dir="synthetic",
        load_end=str(dates.max().date()),
        horizon=2,
        wide=wide,
        raw_close=raw_close,
        forward_returns=forward_returns,
    )


def test_factor_feature_panel_uses_only_signal_date_universe():
    context = make_context()
    panel = build_factor_feature_panel(
        context,
        {"F-01": "rank(close)"},
    )
    assert panel.row_count > 0
    assert panel.features.shape[1] == 1
    assert panel.asset_codes.max() < 15
    assert np.isfinite(panel.target_rank).all()


def test_lightgbm_config_separates_tuning_and_test_periods():
    config = LightGBMConfig(
        tuning_train_start="2012-08-01",
        tuning_train_end="2012-11-30",
        tuning_validation_start="2013-01-02",
        tuning_validation_end="2013-02-28",
        final_train_start="2012-08-01",
        final_train_end="2013-02-28",
        test_start="2013-04-03",
        test_end="2013-05-31",
        label_horizon=2,
        purge_trading_days=3,
        min_cross_section=5,
        n_estimators=12,
        min_child_samples=2,
        early_stopping_rounds=3,
        n_jobs=1,
    )
    assert config.final_train_end >= config.tuning_validation_end


def test_lightgbm_evaluation_returns_validation_and_test_metrics():
    context = make_context()
    config = LightGBMConfig(
        tuning_train_start="2012-08-01",
        tuning_train_end="2012-11-30",
        tuning_validation_start="2013-01-02",
        tuning_validation_end="2013-02-28",
        final_train_start="2012-08-01",
        final_train_end="2013-02-28",
        test_start="2013-04-03",
        test_end="2013-05-31",
        label_horizon=2,
        purge_trading_days=3,
        min_cross_section=5,
        n_estimators=12,
        min_child_samples=2,
        early_stopping_rounds=3,
        n_jobs=1,
        num_leaves=7,
    )
    result, predictions = run_lightgbm_evaluation(
        context=context,
        factor_formulas={"F-01": "rank(close)"},
        config=config,
    )

    assert result.feature_count == 1
    assert result.train_rows_for_early_stopping > 0
    assert result.validation_rows > 0
    assert result.final_train_rows > result.train_rows_for_early_stopping
    assert result.test_rows > 0
    assert "mean_rank_ic" in result.test_metrics
    assert not predictions.empty
    assert {"date", "permno", "prediction", "target_rank", "forward_return"} <= set(
        predictions.columns
    )
