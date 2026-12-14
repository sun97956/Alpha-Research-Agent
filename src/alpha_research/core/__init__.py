"""Core research contracts and bounded orchestration."""

from .research_loop import ResearchLoop, ResearchLoopLimits, ResearchRoundResult
from .schemas import (
    ExperimentSpec,
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchMemoryEntry,
    ResearchTask,
    ReviewDecision,
)

__all__ = [
    "ExperimentSpec",
    "FactorCandidate",
    "HypothesisCard",
    "MetricValue",
    "ResearchLoop",
    "ResearchLoopLimits",
    "ResearchMemoryEntry",
    "ResearchRoundResult",
    "ResearchTask",
    "ReviewDecision",
]
