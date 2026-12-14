"""Deterministic factor and downstream model evaluation."""

from .context import EvaluationContext, evaluate_formula_in_context, load_evaluation_context
from .evaluator import DeterministicFactorEvaluator
from .labels import make_forward_returns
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
    "daily_rank_ic",
    "evaluate_factor",
    "evaluate_formula_in_context",
    "load_evaluation_context",
    "make_forward_returns",
    "newey_west_mean_tstat",
]
