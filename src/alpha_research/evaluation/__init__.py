"""Deterministic factor, LightGBM, and downstream model evaluation."""

from .context import (
    EvaluationContext,
    evaluate_formula_in_context,
    load_evaluation_context,
)
from .comparison import eligible_validation_rows, select_matched_factor_ids
from .evaluator import DeterministicFactorEvaluator
from .lifecycle_validation import append_validation_observations, observation_from_summary
from .labels import make_forward_returns
from .lightgbm import (
    LightGBMConfig,
    LightGBMEvaluationResult,
    build_factor_feature_panel,
    run_lightgbm_evaluation,
    save_lightgbm_result,
)
from .metrics import (
    EvaluationSummary,
    daily_rank_ic,
    evaluate_factor,
    newey_west_mean_tstat,
)

__all__ = [
    "DeterministicFactorEvaluator",
    "EvaluationContext",
    "EvaluationSummary",
    "LightGBMConfig",
    "LightGBMEvaluationResult",
    "build_factor_feature_panel",
    "append_validation_observations",
    "daily_rank_ic",
    "eligible_validation_rows",
    "evaluate_factor",
    "evaluate_formula_in_context",
    "load_evaluation_context",
    "make_forward_returns",
    "newey_west_mean_tstat",
    "observation_from_summary",
    "run_lightgbm_evaluation",
    "save_lightgbm_result",
    "select_matched_factor_ids",
]
