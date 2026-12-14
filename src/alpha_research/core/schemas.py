"""Typed, serializable artifacts shared across agents and deterministic tools.

These schemas define contracts only. They intentionally do not call an LLM,
evaluate a formula, or assign predictive performance.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

ReviewStatus = Literal["accept", "revise", "reject"]
FactorLifecycle = Literal["PROVISIONAL", "ACTIVE", "WATCH", "QUARANTINE", "RETIRED"]


def _require_text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


@dataclass(frozen=True)
class ResearchTask:
    task_id: str
    research_question: str
    scope: tuple[str, ...]
    data_as_of: str
    budget_id: str
    target_definition: str = "close(t+21) / close(t+1) - 1 (20-trading-day forward return)"
    context_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_text("task_id", self.task_id)
        _require_text("research_question", self.research_question)
        _require_text("data_as_of", self.data_as_of)
        _require_text("budget_id", self.budget_id)
        _require_text("target_definition", self.target_definition)
        if not self.scope:
            raise ValueError("scope must contain at least one research direction")


@dataclass(frozen=True)
class HypothesisCard:
    hypothesis_id: str
    task_id: str
    title: str
    economic_mechanism: str
    expected_direction: int
    target_definition: str
    falsification_criteria: tuple[str, ...]
    novelty_claim: str
    created_at: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )
    evidence_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in (
            "hypothesis_id", "task_id", "title", "economic_mechanism",
            "target_definition", "novelty_claim", "created_at",
        ):
            _require_text(name, getattr(self, name))
        if self.expected_direction not in (-1, 1):
            raise ValueError("expected_direction must be -1 or +1")
        if not self.falsification_criteria:
            raise ValueError("hypothesis must define at least one falsification criterion")


@dataclass(frozen=True)
class FactorCandidate:
    candidate_id: str
    hypothesis_id: str
    researcher_id: str
    formula: str
    parent_factor_ids: tuple[str, ...] = ()
    method_tags: tuple[str, ...] = ()
    expected_direction: int = 1
    rationale: str = ""
    submitted_at: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    def __post_init__(self) -> None:
        for name in ("candidate_id", "hypothesis_id", "researcher_id", "formula", "submitted_at"):
            _require_text(name, getattr(self, name))
        if self.expected_direction not in (-1, 1):
            raise ValueError("candidate expected_direction must be -1 or +1")

    @property
    def formula_sha256(self) -> str:
        return hashlib.sha256(self.formula.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReviewDecision:
    candidate_id: str
    reviewer_id: str
    status: ReviewStatus
    rationale: str
    concerns: tuple[str, ...] = ()
    required_changes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_text("candidate_id", self.candidate_id)
        _require_text("reviewer_id", self.reviewer_id)
        _require_text("rationale", self.rationale)
        if self.status not in ("accept", "revise", "reject"):
            raise ValueError(f"unsupported review status: {self.status}")
        if self.status == "revise" and not self.required_changes:
            raise ValueError("a revise decision must specify required_changes")


@dataclass(frozen=True)
class ExperimentSpec:
    experiment_id: str
    method_group: Literal["seed", "traditional_search", "single_agent", "multi_agent"]
    data_version: str
    code_commit: str
    train_start: str
    train_end: str
    validation_start: str
    validation_end: str
    test_start: str
    test_end: str
    label_horizon_days: int
    random_seed: int
    candidate_budget: int
    evaluator_budget: int
    config: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in (
            "experiment_id", "data_version", "code_commit", "train_start",
            "train_end", "validation_start", "validation_end", "test_start", "test_end",
        ):
            _require_text(name, getattr(self, name))
        if self.label_horizon_days <= 0:
            raise ValueError("label_horizon_days must be positive")
        if self.candidate_budget <= 0 or self.evaluator_budget <= 0:
            raise ValueError("candidate and evaluator budgets must be positive")
        if self.method_group not in (
            "seed", "traditional_search", "single_agent", "multi_agent"
        ):
            raise ValueError(f"unsupported method_group: {self.method_group}")


@dataclass(frozen=True)
class MetricValue:
    name: str
    value: float | None
    sample_size: int | None = None
    period: str | None = None

    def __post_init__(self) -> None:
        _require_text("name", self.name)
        if self.value is not None and not math.isfinite(self.value):
            raise ValueError(f"metric {self.name} must be finite or None")
        if self.sample_size is not None and self.sample_size < 0:
            raise ValueError("sample_size cannot be negative")


@dataclass(frozen=True)
class ResearchMemoryEntry:
    memory_id: str
    owner_id: str
    visibility: Literal["private", "shared"]
    entry_type: Literal["hypothesis", "success", "failure", "warning", "lesson"]
    content: str
    source_experiment_ids: tuple[str, ...]
    evidence_refs: tuple[str, ...] = ()
    created_at: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    def __post_init__(self) -> None:
        for name in ("memory_id", "owner_id", "content", "created_at"):
            _require_text(name, getattr(self, name))
        if self.visibility not in ("private", "shared"):
            raise ValueError("visibility must be private or shared")
        if not self.source_experiment_ids and self.entry_type != "hypothesis":
            raise ValueError("evidence-backed memory must reference a source experiment")


def to_json_dict(value: Any) -> dict[str, Any]:
    """Convert a dataclass artifact to a JSON-compatible dictionary."""
    if not hasattr(value, "__dataclass_fields__"):
        raise TypeError("to_json_dict expects a dataclass instance")
    return asdict(value)


def canonical_json(value: Any) -> str:
    """Stable JSON serialization for experiment hashing and audit records."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
