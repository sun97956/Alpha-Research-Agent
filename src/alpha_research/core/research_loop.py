"""Minimal single-round research orchestration without a model-runtime dependency."""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from alpha_research.core.protocols import (
    DeterministicEvaluator,
    FactorBuilder,
    Researcher,
    ResultAnalyst,
    Reviewer,
)
from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    ResearchMemoryEntry,
    ResearchTask,
)
from alpha_research.memory.store import MemoryStore
from alpha_research.storage.journal import JsonlJournal


@dataclass(frozen=True)
class ResearchLoopLimits:
    max_hypotheses: int = 4
    max_candidates: int = 12
    max_evaluations: int = 12

    def __post_init__(self) -> None:
        if self.max_hypotheses < 1:
            raise ValueError("max_hypotheses must be positive")
        if self.max_candidates < 1:
            raise ValueError("max_candidates must be positive")
        if self.max_evaluations < 0:
            raise ValueError("max_evaluations cannot be negative")


@dataclass(frozen=True)
class ResearchRoundResult:
    round_id: str
    hypothesis_count: int
    candidate_count: int
    accepted_count: int
    revise_count: int
    rejected_count: int
    evaluated_count: int
    memory_update_count: int
    ledger_path: str


class ResearchLoop:
    """Run a bounded hypothesis -> candidate -> review -> evaluation round.

    Concrete LLM/runtime implementations are injected through the protocols.
    This class owns sequencing, budget enforcement, artifact validation, and
    event recording; it does not implement or assume a particular LLM provider.
    """

    def __init__(
        self,
        artifact_root: str | Path = "experiments",
        limits: ResearchLoopLimits | None = None,
    ) -> None:
        self.artifact_root = Path(artifact_root)
        self.limits = limits or ResearchLoopLimits()

    def run_round(
        self,
        task: ResearchTask,
        researcher_id: str,
        researcher: Researcher,
        factor_builder: FactorBuilder,
        reviewer: Reviewer,
        evaluator: DeterministicEvaluator,
        relevant_memory: Sequence[ResearchMemoryEntry] = (),
        analyst: ResultAnalyst | None = None,
        memory_store: MemoryStore | None = None,
        memory_query: str | None = None,
        memory_limit: int = 8,
        round_id: str | None = None,
    ) -> ResearchRoundResult:
        if not researcher_id.strip():
            raise ValueError("researcher_id must be non-empty")
        chosen_round_id = round_id or (
            f"{task.task_id}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}"
        )
        safe_round_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", chosen_round_id)
        if safe_round_id in {"", ".", ".."}:
            raise ValueError("round_id does not produce a safe artifact directory")

        ledger_path = self.artifact_root / safe_round_id / "ledger.jsonl"
        if ledger_path.exists():
            raise FileExistsError(
                f"research round already exists and is immutable: {ledger_path}"
            )
        journal = JsonlJournal(ledger_path, round_id=chosen_round_id)
        recorded_runtime_ids: set[str] = set()

        def record_runtime(role_name: str, role: object) -> None:
            client = getattr(role, "cli", None)
            run = getattr(client, "last_result", None)
            if run is None:
                return
            identity = run.session_id or hashlib.sha256(run.text.encode("utf-8")).hexdigest()
            if identity in recorded_runtime_ids:
                return
            recorded_runtime_ids.add(identity)
            event_counts = Counter(
                event.get("type", "unknown") for event in run.events
            )
            journal.append(
                "runtime_invocation",
                {
                    "role": role_name,
                    "session_id": run.session_id,
                    "return_code": run.return_code,
                    "event_counts": dict(sorted(event_counts.items())),
                    "tool_calls": [
                        {
                            "tool": call.tool,
                            "status": call.status,
                            "title": call.title,
                        }
                        for call in run.tool_calls
                    ],
                    "response_sha256": hashlib.sha256(
                        run.text.encode("utf-8")
                    ).hexdigest(),
                    "response_characters": len(run.text),
                },
            )

        if memory_limit < 1:
            raise ValueError("memory_limit must be positive")
        memory_context = list(relevant_memory)
        if memory_store is not None:
            retrieved = memory_store.retrieve(
                owner_id=researcher_id,
                query=memory_query or task.research_question,
                limit=memory_limit,
            )
            seen_memory_ids = {entry.memory_id for entry in memory_context}
            for entry in retrieved:
                if entry.memory_id not in seen_memory_ids:
                    memory_context.append(entry)
                    seen_memory_ids.add(entry.memory_id)

        journal.append("task_created", task)
        journal.append("memory_context_loaded", memory_context)

        hypotheses: list[HypothesisCard] = []
        candidates: list[FactorCandidate] = []
        accepted_count = 0
        revise_count = 0
        rejected_count = 0
        evaluated_count = 0
        memory_count = 0

        try:
            try:
                proposed = list(researcher.propose(task, memory_context))
            finally:
                record_runtime("researcher", researcher)
            journal.append("hypotheses_proposed", proposed)
            if len(proposed) > self.limits.max_hypotheses:
                journal.append(
                    "hypothesis_budget_applied",
                    {
                        "proposed": len(proposed),
                        "used": self.limits.max_hypotheses,
                    },
                )
            hypotheses = proposed[: self.limits.max_hypotheses]

            seen_hypothesis_ids: set[str] = set()
            for hypothesis in hypotheses:
                if hypothesis.task_id != task.task_id:
                    raise ValueError(
                        f"hypothesis {hypothesis.hypothesis_id} references "
                        f"task {hypothesis.task_id}, expected {task.task_id}"
                    )
                if hypothesis.hypothesis_id in seen_hypothesis_ids:
                    raise ValueError(f"duplicate hypothesis id: {hypothesis.hypothesis_id}")
                seen_hypothesis_ids.add(hypothesis.hypothesis_id)
                journal.append("hypothesis_registered", hypothesis)

                if len(candidates) >= self.limits.max_candidates:
                    journal.append(
                        "candidate_generation_skipped_budget",
                        {"hypothesis_id": hypothesis.hypothesis_id},
                    )
                    continue

                try:
                    proposed_candidates = list(
                        factor_builder.construct(hypothesis, researcher_id)
                    )
                finally:
                    record_runtime("factor_builder", factor_builder)
                journal.append(
                    "candidates_proposed",
                    {
                        "hypothesis_id": hypothesis.hypothesis_id,
                        "candidates": proposed_candidates,
                    },
                )
                remaining_budget = self.limits.max_candidates - len(candidates)
                if len(proposed_candidates) > remaining_budget:
                    journal.append(
                        "candidate_budget_applied",
                        {
                            "hypothesis_id": hypothesis.hypothesis_id,
                            "proposed": len(proposed_candidates),
                            "used": remaining_budget,
                        },
                    )
                for candidate in proposed_candidates[:remaining_budget]:
                    if candidate.hypothesis_id != hypothesis.hypothesis_id:
                        raise ValueError(
                            f"candidate {candidate.candidate_id} has mismatched hypothesis id"
                        )
                    if candidate.researcher_id != researcher_id:
                        raise ValueError(
                            f"candidate {candidate.candidate_id} has mismatched researcher id"
                        )
                    candidates.append(candidate)

            candidate_ids = [candidate.candidate_id for candidate in candidates]
            if len(candidate_ids) != len(set(candidate_ids)):
                raise ValueError("candidate_id values must be unique within a research round")

            if len(candidates) > self.limits.max_candidates:
                journal.append(
                    "candidate_budget_applied",
                    {
                        "proposed": len(candidates),
                        "used": self.limits.max_candidates,
                    },
                )
            candidates_to_review = candidates[: self.limits.max_candidates]
            hypothesis_by_id = {item.hypothesis_id: item for item in hypotheses}

            for candidate in candidates_to_review:
                journal.append("candidate_registered", candidate)
                originating_hypothesis = hypothesis_by_id[candidate.hypothesis_id]
                try:
                    decision = reviewer.review(originating_hypothesis, candidate)
                finally:
                    record_runtime("reviewer", reviewer)
                if decision.candidate_id != candidate.candidate_id:
                    raise ValueError("review decision candidate_id does not match candidate")
                journal.append("review_decision", decision)

                if decision.status == "revise":
                    revise_count += 1
                    continue
                if decision.status == "reject":
                    rejected_count += 1
                    continue
                accepted_count += 1

                if evaluated_count >= self.limits.max_evaluations:
                    journal.append(
                        "evaluation_skipped_budget",
                        {"candidate_id": candidate.candidate_id},
                    )
                    continue

                metrics = list(evaluator.evaluate(candidate))
                evaluated_count += 1
                journal.append(
                    "candidate_evaluated",
                    {
                        "candidate_id": candidate.candidate_id,
                        "metrics": metrics,
                    },
                )

                if analyst is not None:
                    try:
                        memory_update = analyst.analyze(
                            originating_hypothesis,
                            candidate,
                            decision,
                            metrics,
                            chosen_round_id,
                        )
                    finally:
                        record_runtime("result_analyst", analyst)
                    if memory_update is not None:
                        if chosen_round_id not in memory_update.source_experiment_ids:
                            raise ValueError(
                                "analyst memory update must reference this round_id "
                                "in source_experiment_ids"
                            )
                        if (
                            memory_update.visibility == "private"
                            and memory_update.owner_id != researcher_id
                        ):
                            raise ValueError(
                                "private memory owner_id must match the researcher_id"
                            )
                        if memory_store is not None:
                            memory_store.append(memory_update)
                        journal.append("memory_updated", memory_update)
                        memory_count += 1

            result = ResearchRoundResult(
                round_id=chosen_round_id,
                hypothesis_count=len(hypotheses),
                candidate_count=len(candidates_to_review),
                accepted_count=accepted_count,
                revise_count=revise_count,
                rejected_count=rejected_count,
                evaluated_count=evaluated_count,
                memory_update_count=memory_count,
                ledger_path=str(journal.path),
            )
            journal.append("round_completed", asdict(result))
            return result
        except Exception as exc:
            journal.append(
                "round_failed",
                {"error_type": type(exc).__name__, "message": str(exc)},
            )
            raise
