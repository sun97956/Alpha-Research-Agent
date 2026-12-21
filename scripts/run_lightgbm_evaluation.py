#!/usr/bin/env python3
"""Run the frozen 50-factor A baseline: internal tuning, 2017-2019 OOS, 2020+ holdout."""
from __future__ import annotations

import argparse
import json

from alpha_research.evaluation.context import load_evaluation_context
from alpha_research.evaluation.lightgbm import (
    LightGBMConfig,
    run_lightgbm_evaluation,
    save_lightgbm_result,
)
from alpha_research.factor.catalog import load_seed_catalog
from alpha_research.factor.validation import FormulaConstraints


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate a frozen factor pool with the common LightGBM protocol."
    )
    parser.add_argument("--data-dir", required=True, help="Directory containing market-data Parquet files")
    parser.add_argument(
        "--factor-pool",
        required=True,
        help="Frozen factor-pool JSON containing 因子/factors",
    )
    parser.add_argument("--load-end", default="2026-09-30")
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--tuning-train-start", default="2000-01-03")
    parser.add_argument("--tuning-train-end", default="2012-11-30")
    parser.add_argument("--tuning-validation-start", default="2013-01-02")
    parser.add_argument("--tuning-validation-end", default="2016-11-30")
    parser.add_argument("--oos-train-end", default="2016-11-30")
    parser.add_argument("--oos-start", default="2017-01-03")
    parser.add_argument("--oos-end", default="2019-11-29")
    parser.add_argument("--final-train-start", default="2000-01-03")
    parser.add_argument("--final-train-end", default="2019-11-29")
    parser.add_argument("--test-start", default="2020-01-02")
    parser.add_argument("--test-end", default="2026-08-31")
    parser.add_argument("--n-estimators", type=int, default=800)
    parser.add_argument("--learning-rate", type=float, default=0.03)
    parser.add_argument("--num-leaves", type=int, default=31)
    parser.add_argument("--min-child-samples", type=int, default=100)
    parser.add_argument("--early-stopping-rounds", type=int, default=50)
    parser.add_argument("--min-cross-section", type=int, default=30)
    parser.add_argument("--hac-lags", type=int, default=20)
    parser.add_argument("--purge-trading-days", type=int, default=21)
    parser.add_argument(
        "--max-rolling-window",
        type=int,
        default=1260,
        help="A-experiment formula validation limit; preserves all 50 frozen seed formulas.",
    )
    parser.add_argument("--random-state", type=int, default=42)
    parser.add_argument("--n-jobs", type=int, default=-1)
    parser.add_argument("--output-json", default="results/lightgbm_metrics.json")
    parser.add_argument(
        "--output-predictions",
        default="results/lightgbm_oos_holdout_predictions.parquet",
    )
    parser.add_argument(
        "--include-nonactive",
        action="store_true",
        help="Include every factor entry, not only entries marked 在池/ACTIVE",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    factors = load_seed_catalog(
        args.factor_pool,
        active_only=not args.include_nonactive,
    )
    if not factors:
        raise ValueError("factor pool contains no factors")
    if len(factors) != 50:
        raise ValueError(
            f"A experiment expects the frozen 50-factor seed pool, got {len(factors)}"
        )
    formulas = {factor.factor_id: factor.formula for factor in factors}

    context = load_evaluation_context(
        data_dir=args.data_dir,
        load_end=args.load_end,
        horizon=args.horizon,
        allow_static_sector=False,
    )
    config = LightGBMConfig(
        tuning_train_start=args.tuning_train_start,
        tuning_train_end=args.tuning_train_end,
        tuning_validation_start=args.tuning_validation_start,
        tuning_validation_end=args.tuning_validation_end,
        oos_train_end=args.oos_train_end,
        oos_start=args.oos_start,
        oos_end=args.oos_end,
        final_train_start=args.final_train_start,
        final_train_end=args.final_train_end,
        test_start=args.test_start,
        test_end=args.test_end,
        label_horizon=args.horizon,
        min_cross_section=args.min_cross_section,
        hac_lags=args.hac_lags,
        n_estimators=args.n_estimators,
        learning_rate=args.learning_rate,
        num_leaves=args.num_leaves,
        min_child_samples=args.min_child_samples,
        early_stopping_rounds=args.early_stopping_rounds,
        random_state=args.random_state,
        n_jobs=args.n_jobs,
        purge_trading_days=args.purge_trading_days,
    )
    constraints = FormulaConstraints(
        max_operators=15,
        max_rolling_window=args.max_rolling_window,
    )
    result, predictions = run_lightgbm_evaluation(
        context=context,
        factor_formulas=formulas,
        config=config,
        constraints=constraints,
    )
    json_path, parquet_path = save_lightgbm_result(
        result,
        predictions,
        args.output_json,
        args.output_predictions,
    )
    print(
        json.dumps(
            {
                "factor_count": len(factors),
                "best_iteration": result.best_iteration,
                "feature_count": result.feature_count,
                "oos_metrics": result.oos_metrics,
                "holdout_metrics": result.test_metrics,
                "metrics_path": str(json_path.resolve()),
                "predictions_path": str(parquet_path.resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
