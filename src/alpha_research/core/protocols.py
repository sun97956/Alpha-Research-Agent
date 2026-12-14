"""Protocols separating agent reasoning from deterministic evaluation."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from .schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchMemoryEntry,
    ResearchTask,
    ReviewDecision,
)


class Researcher(Protocol):
    def propose(
        self,
        task: ResearchTask,
        relevant_memory: Sequence[ResearchMemoryEntry],
    ) -> Sequence[HypothesisCard]:
        """Return hypotheses written before candidate evaluation."""
        ...


class FactorBuilder(Protocol):
    def construct(
        self,
        hypothesis: HypothesisCard,
        researcher_id: str,
    ) -> Sequence[FactorCandidate]:
        """Translate a reviewed hypothesis into formula candidates."""
        ...

    def revise(
        self,
        hypothesis: HypothesisCard,
        candidate: FactorCandidate,
        decision: ReviewDecision,
        researcher_id: str,
    ) -> FactorCandidate:
        """Return a complete revision that addresses reviewer feedback."""
        ...


class Reviewer(Protocol):
    def review(
        self,
        hypothesis: HypothesisCard,
        candidate: FactorCandidate,
    ) -> ReviewDecision:
        """Review formula alignment against its originating hypothesis."""

        ...


class DeterministicEvaluator(Protocol):
    def evaluate(self, candidate: FactorCandidate) -> Sequence[MetricValue]:
        """Compute metrics from versioned data; never delegate calculations to an LLM."""
        ...



class ResultAnalyst(Protocol):
    def analyze(
        self,
        hypothesis: HypothesisCard,
        candidate: FactorCandidate,
        review: ReviewDecision,
        metrics: Sequence[MetricValue],
        round_id: str,
    ) -> ResearchMemoryEntry | None:
        """Turn measured outcomes into evidence-linked memory, or return None."""
        ...
