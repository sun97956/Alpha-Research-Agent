"""Reusable in-memory context for evaluating many factor candidates."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from alpha_research.evaluation.labels import make_forward_returns
from alpha_research.evaluation.metrics import EvaluationSummary, evaluate_factor
from alpha_research.factor import formula_engine as engine
from alpha_research.factor.validation import FormulaConstraints, validate_formula


@dataclass
class EvaluationContext:
    data_dir: str
    load_end: str
    horizon: int
    wide: dict[str, pd.DataFrame]
    raw_close: pd.DataFrame
    forward_returns: pd.DataFrame

    @property
    def universe_close(self) -> pd.DataFrame:
        return self.wide["close"]


def load_evaluation_context(
    data_dir: str | Path,
    load_end: str,
    horizon: int = 20,
    allow_static_sector: bool = False,
) -> EvaluationContext:
    """Load the market panel once for a complete research round.

    Formula fields are membership-masked at each signal date. Raw close prices
    are retained separately to construct labels without future-membership
    filtering.
    """
    if horizon < 1:
        raise ValueError("horizon must be at least 1")
    engine.configure(
        data_dir=data_dir,
        load_end=load_end,
        allow_static_sector=allow_static_sector,
    )
    loaded = engine.load_wide(include_raw_close=True)
    raw_close = loaded.pop("raw_close")
    forward_returns = make_forward_returns(raw_close, horizon=horizon)
    return EvaluationContext(
        data_dir=str(Path(data_dir).resolve()),
        load_end=load_end,
        horizon=horizon,
        wide=loaded,
        raw_close=raw_close,
        forward_returns=forward_returns,
    )


def evaluate_formula_in_context(
    formula: str,
    context: EvaluationContext,
    start_date: str,
    end_date: str,
    expected_direction: int = 1,
    min_cross_section: int = 30,
    hac_lags: int = 20,
    constraints: FormulaConstraints | None = None,
    allow_static_sector: bool = False,
) -> EvaluationSummary:
    """Evaluate one formula against an already-loaded, immutable data context."""
    validation = validate_formula(
        formula,
        constraints=constraints,
        allow_static_sector=allow_static_sector,
    )
    if not validation.accepted:
        raise ValueError("formula rejected: " + "; ".join(validation.reasons))

    factor = engine.eval_formula(formula, context.wide)
    return evaluate_factor(
        factor=factor,
        forward_returns=context.forward_returns,
        universe_close=context.universe_close,
        start_date=start_date,
        end_date=end_date,
        min_cross_section=min_cross_section,
        hac_lags=hac_lags,
        expected_direction=expected_direction,
    )


def evaluation_record(
    formula: str,
    context: EvaluationContext,
    summary: EvaluationSummary,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    """Serialize a compact formula evaluation result."""
    import hashlib

    return {
        "formula": formula,
        "formula_sha256": hashlib.sha256(formula.encode("utf-8")).hexdigest(),
        "data_dir": context.data_dir,
        "load_end": context.load_end,
        "evaluation_start": start_date,
        "evaluation_end": end_date,
        "label": f"close(t+{context.horizon + 1}) / close(t+1) - 1",
        "label_horizon_trading_days": context.horizon,
        "metrics": summary.to_dict(),
    }
