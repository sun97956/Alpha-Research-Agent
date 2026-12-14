"""Core research contracts and bounded orchestration."""

from .multi_agent import (
    MultiAgentScheduler,
    ResearchAssignment,
    ResearcherBudget,
    ResearcherProfile,
)
from .multi_agent_manager import (
    MultiAgentResearchManager,
    MultiAgentRoundResult,
    ResearcherRoundSummary,
)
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
    "MultiAgentResearchManager",
    "MultiAgentRoundResult",
    "MultiAgentScheduler",
    "ResearchAssignment",
    "ResearcherBudget",
    "ResearcherProfile",\n    "ResearcherRoundSummary",
    "ResearchLoop",
    "ResearchLoopLimits",
    "ResearchMemoryEntry",
    "ResearchRoundResult",
    "ResearchTask",
    "ReviewDecision",
]
