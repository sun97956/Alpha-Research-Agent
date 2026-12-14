"""Adapter implementing the shared deterministic evaluator protocol."""
from __future__ import annotations

from collections.abc import Sequence

from alpha_research.core.schemas import FactorCandidate, MetricValue
from alpha_research.evaluation.context import EvaluationContext, evaluate_formula_in_context
from alpha_research.factor.validation import FormulaConstraints


class DeterministicFactorEvaluator:
    """Evaluate candidates with one preloaded data context and frozen rules."""

    def __init__(
        self,
        context: EvaluationContext,
        start_date: str,
        end_date: str,
        min_cross_section: int = 30,
        hac_lags: int = 20,
        constraints: FormulaConstraints | None = None,
        allow_static_sector: bool = False,
    ) -> None:
        self.context = context
        self.start_date = start_date
        self.end_date = end_date
        self.min_cross_section = min_cross_section
        self.hac_lags = hac_lags
        self.constraints = constraints or FormulaConstraints()
        self.allow_static_sector = allow_static_sector

    def evaluate(self, candidate: FactorCandidate) -> Sequence[MetricValue]:
        summary = evaluate_formula_in_context(
            formula=candidate.formula,
            context=self.context,
            start_date=self.start_date,
            end_date=self.end_date,
            expected_direction=candidate.expected_direction,
            min_cross_section=self.min_cross_section,
            hac_lags=self.hac_lags,
            constraints=self.constraints,
            allow_static_sector=self.allow_static_sector,
        )
        sample_size = summary.n_valid_days
        period = f"{self.start_date}..{self.end_date}"
        values = {
            "mean_rank_ic": summary.mean_rank_ic,
            "directional_mean_rank_ic": summary.directional_mean_rank_ic,
            "icir": summary.icir,
            "directional_icir": summary.directional_icir,
            "hac_tstat": summary.hac_tstat,
            "coverage": summary.coverage,
            "positive_ic_day_rate": summary.positive_ic_day_rate,
            "directional_positive_ic_day_rate": summary.directional_positive_ic_day_rate,
            "mean_cross_section_size": summary.mean_cross_section_size,
        }
        return tuple(
            MetricValue(
                name=name,
                value=float(value) if value is not None else None,
                sample_size=sample_size,
                period=period,
            )
            for name, value in values.items()
        )
