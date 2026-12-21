"""Downstream LightGBM evaluation for frozen factor pools.

The LLM layer does not select hyperparameters or compute metrics. Factors are
calculated by the deterministic formula engine, features are ranked within
each signal date, and all model predictions are evaluated by the common
Rank-IC/HAC evaluator.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from alpha_research.evaluation.context import EvaluationContext
from alpha_research.evaluation.metrics import EvaluationSummary, evaluate_factor
from alpha_research.factor import formula_engine
from alpha_research.factor.validation import FormulaConstraints, validate_formula


@dataclass(frozen=True)
class LightGBMConfig:
    tuning_train_start: str = "2000-01-03"
    tuning_train_end: str = "2012-11-30"
    tuning_validation_start: str = "2013-01-02"
    tuning_validation_end: str = "2016-11-30"
    oos_train_end: str = "2016-11-30"
    oos_start: str = "2017-01-03"
    oos_end: str = "2019-11-29"
    final_train_start: str = "2000-01-03"
    final_train_end: str = "2019-11-29"
    test_start: str = "2020-01-02"
    test_end: str = "2026-08-31"
    label_horizon: int = 20
    min_cross_section: int = 30
    hac_lags: int = 20
    n_estimators: int = 800
    learning_rate: float = 0.03
    num_leaves: int = 31
    max_depth: int = -1
    min_child_samples: int = 100
    subsample: float = 0.8
    colsample_bytree: float = 0.8
    reg_lambda: float = 1.0
    early_stopping_rounds: int = 50
    random_state: int = 42
    n_jobs: int = -1
    purge_trading_days: int = 21

    def __post_init__(self) -> None:
        if self.label_horizon < 1:
            raise ValueError("label_horizon must be positive")
        if self.min_cross_section < 2:
            raise ValueError("min_cross_section must be at least 2")
        if self.n_estimators < 1 or self.early_stopping_rounds < 1:
            raise ValueError("estimator and early-stopping counts must be positive")
        if self.num_leaves < 2 or self.min_child_samples < 1:
            raise ValueError("invalid LightGBM tree configuration")
        if not 0.0 < self.learning_rate <= 1.0:
            raise ValueError("learning_rate must be in (0, 1]")
        if not 0.0 < self.subsample <= 1.0 or not 0.0 < self.colsample_bytree <= 1.0:
            raise ValueError("subsample and colsample_bytree must be in (0, 1]")
        if self.purge_trading_days < self.label_horizon + 1:
            raise ValueError("purge_trading_days must be at least horizon + 1")
        dates = [
            pd.Timestamp(self.tuning_train_start),
            pd.Timestamp(self.tuning_train_end),
            pd.Timestamp(self.tuning_validation_start),
            pd.Timestamp(self.tuning_validation_end),
            pd.Timestamp(self.oos_start),
            pd.Timestamp(self.oos_end),
            pd.Timestamp(self.test_start),
            pd.Timestamp(self.test_end),
        ]
        if dates != sorted(dates):
            raise ValueError("train, validation, final-train, and test dates must be chronological")
        if pd.Timestamp(self.tuning_train_end) >= pd.Timestamp(self.tuning_validation_start):
            raise ValueError("tuning_train_end must be before tuning_validation_start")
        if pd.Timestamp(self.tuning_validation_end) >= pd.Timestamp(self.oos_start):
            raise ValueError("tuning_validation_end must be before oos_start")
        if pd.Timestamp(self.oos_end) >= pd.Timestamp(self.test_start):
            raise ValueError("oos_end must be before test_start")
        if not (
            pd.Timestamp(self.tuning_validation_end)
            <= pd.Timestamp(self.oos_train_end)
            < pd.Timestamp(self.oos_start)
        ):
            raise ValueError("oos_train_end must include the tuning period and precede oos_start")
        if pd.Timestamp(self.final_train_start) > pd.Timestamp(self.tuning_train_start):
            raise ValueError("final_train_start cannot be later than tuning_train_start")
        if pd.Timestamp(self.final_train_end) < pd.Timestamp(self.oos_end):
            raise ValueError("final_train_end must include the complete OOS period")
        if pd.Timestamp(self.final_train_end) >= pd.Timestamp(self.test_start):
            raise ValueError("final_train_end must be before test_start")


@dataclass
class FactorFeaturePanel:
    """Flattened daily cross-sectional factor features and aligned targets."""

    features: np.ndarray
    target_rank: np.ndarray
    target_return: np.ndarray
    date_codes: np.ndarray
    asset_codes: np.ndarray
    dates: pd.DatetimeIndex
    assets: pd.Index
    feature_names: tuple[str, ...]
    feature_coverage: dict[str, float]

    @property
    def row_count(self) -> int:
        return int(self.features.shape[0])


@dataclass(frozen=True)
class LightGBMEvaluationResult:
    best_iteration: int
    feature_count: int
    feature_coverage: dict[str, float]
    train_rows_for_early_stopping: int
    validation_rows: int
    oos_train_rows: int
    oos_rows: int
    final_train_rows: int
    test_rows: int
    tuning_validation_metrics: dict[str, Any]
    oos_metrics: dict[str, Any]
    test_metrics: dict[str, Any]
    config: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_factor_feature_panel(
    context: EvaluationContext,
    factor_formulas: dict[str, str],
    constraints: FormulaConstraints | None = None,
) -> FactorFeaturePanel:
    """Calculate daily cross-sectional percentile-rank features for a frozen pool.

    Allocate the feature matrix only for signal-date universe rows with mature
    labels. This avoids holding a full date x asset x factor tensor and then
    copying it again when flattening the eligible rows.
    """
    if not factor_formulas:
        raise ValueError("factor_formulas must contain at least one factor")
    if len(factor_formulas) != len(set(factor_formulas)):
        raise ValueError("factor IDs must be unique")
    if any(not isinstance(key, str) or not key.strip() for key in factor_formulas):
        raise ValueError("factor IDs must be non-empty strings")

    limits = constraints or FormulaConstraints()
    dates = context.universe_close.index.intersection(
        context.forward_returns.index
    ).sort_values()
    assets = context.universe_close.columns.intersection(
        context.forward_returns.columns
    )
    if len(dates) == 0 or len(assets) == 0:
        raise ValueError("evaluation context has no common dates/assets")

    universe_frame = context.universe_close.reindex(
        index=dates,
        columns=assets,
    ).notna()
    universe = universe_frame.to_numpy(dtype=bool)
    raw_target_frame = (
        context.forward_returns.reindex(index=dates, columns=assets)
        .replace([np.inf, -np.inf], np.nan)
        .where(universe_frame)
    )
    target_return_matrix = raw_target_frame.to_numpy(dtype=np.float32)
    target_rank_matrix = raw_target_frame.rank(
        axis=1,
        method="average",
        pct=True,
    ).to_numpy(dtype=np.float32)

    valid_target = np.isfinite(target_return_matrix) & np.isfinite(target_rank_matrix)
    base_eligible = universe & valid_target
    eligible_flat_indices = np.flatnonzero(base_eligible.ravel())
    if eligible_flat_indices.size == 0:
        raise ValueError("no eligible stock-date rows remain after label alignment")

    target_return = target_return_matrix.ravel()[eligible_flat_indices]
    target_rank = target_rank_matrix.ravel()[eligible_flat_indices]
    del raw_target_frame, target_return_matrix, target_rank_matrix, universe, valid_target

    feature_names = tuple(factor_formulas.keys())
    features = np.full(
        (eligible_flat_indices.size, len(feature_names)),
        np.nan,
        dtype=np.float32,
    )

    for feature_index, (factor_id, formula) in enumerate(factor_formulas.items()):
        validation = validate_formula(
            formula,
            constraints=limits,
            allow_static_sector=False,
        )
        if not validation.accepted:
            raise ValueError(
                f"factor {factor_id} formula rejected: "
                + "; ".join(validation.reasons)
            )

        values = formula_engine.eval_formula(formula, context.wide)
        values = values.reindex(index=dates, columns=assets)
        values = values.replace([np.inf, -np.inf], np.nan)
        values = values.where(universe_frame)
        ranked_values = values.rank(
            axis=1,
            method="average",
            pct=True,
        ).to_numpy(dtype=np.float32)
        features[:, feature_index] = ranked_values.ravel()[eligible_flat_indices]
        del values, ranked_values

    feature_coverage = {
        name: float(np.isfinite(features[:, index]).mean())
        for index, name in enumerate(feature_names)
    }
    has_feature = np.isfinite(features).any(axis=1)
    if not has_feature.any():
        raise ValueError("no eligible stock-date rows remain after feature/label alignment")
    if not has_feature.all():
        features = features[has_feature]
        target_rank = target_rank[has_feature]
        target_return = target_return[has_feature]
        eligible_flat_indices = eligible_flat_indices[has_feature]

    asset_count = len(assets)
    date_codes = (eligible_flat_indices // asset_count).astype(np.int32, copy=False)
    asset_codes = (eligible_flat_indices % asset_count).astype(np.int32, copy=False)

    return FactorFeaturePanel(
        features=features,
        target_rank=target_rank,
        target_return=target_return,
        date_codes=date_codes,
        asset_codes=asset_codes,
        dates=pd.DatetimeIndex(dates),
        assets=assets,
        feature_names=feature_names,
        feature_coverage=feature_coverage,
    )


def _range_mask(
    panel: FactorFeaturePanel,
    start: str,
    end: str,
) -> np.ndarray:
    signal_dates = panel.dates.to_numpy()[panel.date_codes]
    return (signal_dates >= np.datetime64(start)) & (
        signal_dates <= np.datetime64(end)
    )


def _purged_signal_end(
    dates: pd.DatetimeIndex,
    next_period_start: str,
    purge_trading_days: int,
) -> pd.Timestamp:
    start_index = int(dates.searchsorted(pd.Timestamp(next_period_start), side="left"))
    last_allowed_index = start_index - purge_trading_days - 1
    if last_allowed_index < 0:
        raise ValueError("not enough history to apply the requested label purge")
    return pd.Timestamp(dates[last_allowed_index])


def _build_model(config: LightGBMConfig, n_estimators: int) -> lgb.LGBMRegressor:
    return lgb.LGBMRegressor(
        objective="regression",
        n_estimators=n_estimators,
        learning_rate=config.learning_rate,
        num_leaves=config.num_leaves,
        max_depth=config.max_depth,
        min_child_samples=config.min_child_samples,
        subsample=config.subsample,
        subsample_freq=1 if config.subsample < 1.0 else 0,
        colsample_bytree=config.colsample_bytree,
        reg_lambda=config.reg_lambda,
        random_state=config.random_state,
        n_jobs=config.n_jobs,
        verbosity=-1,
    )


def _summary_for_rows(
    context: EvaluationContext,
    panel: FactorFeaturePanel,
    row_mask: np.ndarray,
    predictions: np.ndarray,
    start_date: str,
    end_date: str,
    config: LightGBMConfig,
) -> EvaluationSummary:
    prediction_matrix = np.full(
        (len(panel.dates), len(panel.assets)),
        np.nan,
        dtype=np.float32,
    )
    selected_codes = panel.date_codes[row_mask]
    selected_assets = panel.asset_codes[row_mask]
    prediction_matrix[selected_codes, selected_assets] = predictions

    prediction_frame = pd.DataFrame(
        prediction_matrix,
        index=panel.dates,
        columns=panel.assets,
    )
    return evaluate_factor(
        factor=prediction_frame,
        forward_returns=context.forward_returns,
        universe_close=context.universe_close,
        start_date=start_date,
        end_date=end_date,
        min_cross_section=config.min_cross_section,
        hac_lags=config.hac_lags,
        expected_direction=1,
    )


def run_lightgbm_evaluation(
    context: EvaluationContext,
    factor_formulas: dict[str, str],
    config: LightGBMConfig | None = None,
    constraints: FormulaConstraints | None = None,
) -> tuple[LightGBMEvaluationResult, pd.DataFrame]:
    """Tune within 2000-2016, evaluate 2017-2019 OOS, then test 2020+."""
    settings = config or LightGBMConfig()
    if context.horizon != settings.label_horizon:
        raise ValueError(
            f"context label horizon {context.horizon} does not match "
            f"config horizon {settings.label_horizon}"
        )

    panel = build_factor_feature_panel(
        context=context,
        factor_formulas=factor_formulas,
        constraints=constraints,
    )

    purged_train_end = _purged_signal_end(
        panel.dates,
        settings.tuning_validation_start,
        settings.purge_trading_days,
    )
    initial_train_end = min(
        pd.Timestamp(settings.tuning_train_end),
        purged_train_end,
    )
    train_mask = _range_mask(
        panel,
        settings.tuning_train_start,
        str(initial_train_end.date()),
    )
    valid_mask = _range_mask(
        panel,
        settings.tuning_validation_start,
        settings.tuning_validation_end,
    )
    if not train_mask.any() or not valid_mask.any():
        raise ValueError("train or validation split has no eligible rows")

    x_train = panel.features[train_mask]
    y_train = panel.target_rank[train_mask]
    x_valid = panel.features[valid_mask]
    y_valid = panel.target_rank[valid_mask]

    tuning_model = _build_model(settings, settings.n_estimators)
    tuning_model.fit(
        x_train,
        y_train,
        eval_set=[(x_valid, y_valid)],
        eval_metric="l2",
        callbacks=[
            lgb.early_stopping(
                settings.early_stopping_rounds,
                verbose=False,
            )
        ],
    )
    best_iteration = int(tuning_model.best_iteration_ or settings.n_estimators)

    purged_oos_train_end = _purged_signal_end(
        panel.dates,
        settings.oos_start,
        settings.purge_trading_days,
    )
    oos_train_end = min(
        pd.Timestamp(settings.oos_train_end),
        purged_oos_train_end,
    )
    oos_train_mask = _range_mask(
        panel,
        settings.final_train_start,
        str(oos_train_end.date()),
    )
    oos_mask = _range_mask(panel, settings.oos_start, settings.oos_end)
    if not oos_train_mask.any() or not oos_mask.any():
        raise ValueError("OOS train or OOS evaluation split has no eligible rows")

    oos_model = _build_model(settings, best_iteration)
    oos_model.fit(
        panel.features[oos_train_mask],
        panel.target_rank[oos_train_mask],
    )
    oos_predictions = oos_model.predict(panel.features[oos_mask])

    purged_final_train_end = _purged_signal_end(
        panel.dates,
        settings.test_start,
        settings.purge_trading_days,
    )
    final_train_end = min(
        pd.Timestamp(settings.final_train_end),
        purged_final_train_end,
    )
    final_train_mask = _range_mask(
        panel,
        settings.final_train_start,
        str(final_train_end.date()),
    )
    test_mask = _range_mask(panel, settings.test_start, settings.test_end)
    if not final_train_mask.any() or not test_mask.any():
        raise ValueError("final train or holdout split has no eligible rows")

    final_model = _build_model(settings, best_iteration)
    final_model.fit(
        panel.features[final_train_mask],
        panel.target_rank[final_train_mask],
    )
    test_predictions = final_model.predict(panel.features[test_mask])

    valid_predictions = tuning_model.predict(x_valid)
    validation_summary = _summary_for_rows(
        context,
        panel,
        valid_mask,
        valid_predictions,
        settings.tuning_validation_start,
        settings.tuning_validation_end,
        settings,
    )
    oos_summary = _summary_for_rows(
        context,
        panel,
        oos_mask,
        oos_predictions,
        settings.oos_start,
        settings.oos_end,
        settings,
    )
    test_summary = _summary_for_rows(
        context,
        panel,
        test_mask,
        test_predictions,
        settings.test_start,
        settings.test_end,
        settings,
    )

    oos_prediction_frame = pd.DataFrame(
        {
            "period": "oos",
            "date": panel.dates.to_numpy()[panel.date_codes[oos_mask]],
            "permno": panel.assets.to_numpy()[panel.asset_codes[oos_mask]],
            "prediction": oos_predictions.astype(np.float32),
            "target_rank": panel.target_rank[oos_mask],
            "forward_return": panel.target_return[oos_mask],
        }
    )
    holdout_prediction_frame = pd.DataFrame(
        {
            "period": "holdout",
            "date": panel.dates.to_numpy()[panel.date_codes[test_mask]],
            "permno": panel.assets.to_numpy()[panel.asset_codes[test_mask]],
            "prediction": test_predictions.astype(np.float32),
            "target_rank": panel.target_rank[test_mask],
            "forward_return": panel.target_return[test_mask],
        }
    )
    prediction_frame = pd.concat(
        [oos_prediction_frame, holdout_prediction_frame],
        ignore_index=True,
    )
    result = LightGBMEvaluationResult(
        best_iteration=best_iteration,
        feature_count=len(panel.feature_names),
        feature_coverage=panel.feature_coverage,
        train_rows_for_early_stopping=int(train_mask.sum()),
        validation_rows=int(valid_mask.sum()),
        oos_train_rows=int(oos_train_mask.sum()),
        oos_rows=int(oos_mask.sum()),
        final_train_rows=int(final_train_mask.sum()),
        test_rows=int(test_mask.sum()),
        tuning_validation_metrics=validation_summary.to_dict(),
        oos_metrics=oos_summary.to_dict(),
        test_metrics=test_summary.to_dict(),
        config=asdict(settings),
    )
    return result, prediction_frame


def save_lightgbm_result(
    result: LightGBMEvaluationResult,
    predictions: pd.DataFrame,
    output_json: str | Path,
    output_predictions: str | Path,
) -> tuple[Path, Path]:
    """Persist JSON metrics and a Parquet prediction audit table."""
    json_path = Path(output_json)
    parquet_path = Path(output_predictions)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    import json

    json_path.write_text(
        json.dumps(result.to_dict(), ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    predictions.to_parquet(parquet_path, index=False)
    return json_path, parquet_path
