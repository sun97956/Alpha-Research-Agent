"""Multi-researcher orchestration with frozen context and delayed memory writes."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Mapping

from alpha_research.core.multi_agent import (
    MultiAgentScheduler,
    ResearcherProfile,
)
from alpha_research.core.protocols import (
    DeterministicEvaluator,
    FactorBuilder,
    Researcher,
    ResultAnalyst,
    Reviewer,
)
from alpha_research.core.research_loop import (
    ResearchLoop,
    ResearchLoopLimits,
    ResearchRoundResult,
)
from alpha_research.core.schemas import ResearchMemoryEntry, ResearchTask
from alpha_research.factor.validation import FormulaConstraints
from alpha_research.factor.validation import FormulaConstraints
from alpha_research.memory.store import MemoryStore


@dataclass(frozen=True)
class MultiAgentRoundResult:
    round_id: str
    researcher_count: int
    total_candidate_budget: int
    total_evaluation_budget: int
    researcher_results: tuple[ResearchRoundResult, ...]

    @property
    def candidate_count(self) -> int:
        return sum(item.candidate_count for item in self.researcher_results)

    @property
    def evaluated_count(self) -> int:
        return sum(item.evaluated_count for item in self.researcher_results)

    @property
    def accepted_count(self) -> int:
        return sum(item.accepted_count for item in self.researcher_results)

    @property
    def memory_update_count(self) -> int:
        return sum(item.memory_update_count for item in self.researcher_results)


class MultiAgentResearchManager:
    """Execute scheduled researchers with isolated private memory.

    Shared memory is retrieved once before any researcher runs. All researchers
    see that same shared snapshot plus only their own private memories. New
    memory records are persisted after every researcher has completed, so an
    earlier researcher cannot influence a later researcher's proposal context.
    """

    def __init__(
        self,
        artifact_root: str | Path = "experiments",
        scheduler: MultiAgentScheduler | None = None,
        formula_constraints: FormulaConstraints | None = None,
        lifecycle_root: str | Path | None = None,
    ) -> None:
        self.artifact_root = Path(artifact_root)
        self.scheduler = scheduler or MultiAgentScheduler()
        self.formula_constraints = formula_constraints or FormulaConstraints()
        self.lifecycle_root = (
            Path(lifecycle_root)
            if lifecycle_root is not None
            else self.artifact_root / "lifecycles"
        )

    def run_round(
        self,
        task: ResearchTask,
        profiles: tuple[ResearcherProfile, ...] | list[ResearcherProfile],
        researchers: Mapping[str, Researcher],
        factor_builder: FactorBuilder,
        reviewer: Reviewer,
        evaluator: DeterministicEvaluator,
        *,
        total_candidate_budget: int,
        total_evaluation_budget: int,
        max_hypotheses_per_researcher: int = 4,
        max_revisions_per_candidate: int = 1,
        memory_store: MemoryStore | None = None,
        analyst: ResultAnalyst | None = None,
        memory_limit: int = 8,
        round_id: str | None = None,
        existing_formulas: tuple[str, ...] | list[str] = (),
    ) -> MultiAgentRoundResult:
        if memory_limit < 1:
            raise ValueError("memory_limit must be positive")
        assignments = self.scheduler.schedule(
            task,
            profiles,
            total_candidate_budget=total_candidate_budget,
            total_evaluation_budget=total_evaluation_budget,
            max_hypotheses_per_researcher=max_hypotheses_per_researcher,
            max_revisions_per_candidate=max_revisions_per_candidate,
        )
        missing = [
            assignment.researcher_id
            for assignment in assignments
            if assignment.researcher_id not in researchers
        ]
        if missing:
            raise ValueError(f"missing researcher implementations: {missing}")

        chosen_round_id = round_id or (
            f"{task.task_id}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}"
        )
        safe_round_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", chosen_round_id)
        if safe_round_id in {"", ".", ".."}:
            raise ValueError("round_id does not produce a safe artifact directory")

        # Freeze shared context before any researcher can write new memories.
        shared_snapshot = (
            memory_store.retrieve(
                owner_id="__shared_snapshot__",
                query=task.research_question,
                limit=memory_limit,
                include_private=False,
                include_shared=True,
            )
            if memory_store is not None
            else []
        )
        safe_researcher_ids = [
            re.sub(r"[^A-Za-z0-9_.-]+", "_", item.researcher_id)
            for item in assignments
        ]
        if len(safe_researcher_ids) != len(set(safe_researcher_ids)):
            raise ValueError("researcher IDs collide after artifact-path normalization")

        private_snapshots = {
            assignment.researcher_id: (
                memory_store.retrieve(
                    owner_id=assignment.private_memory_owner_id,
                    query=assignment.task.research_question,
                    limit=memory_limit,
                    include_private=True,
                    include_shared=False,
                )
                if memory_store is not None
                else []
            )
            for assignment in assignments
        }

        results: list[ResearchRoundResult] = []
        for assignment in assignments:
            limits = ResearchLoopLimits(
                max_hypotheses=assignment.budget.max_hypotheses,
                max_candidates=assignment.budget.max_candidates,
                max_evaluations=assignment.budget.max_evaluations,
                max_revisions_per_candidate=assignment.budget.max_revisions_per_candidate,
            )
            loop = ResearchLoop(
                artifact_root=self.artifact_root,
                limits=limits,
                formula_constraints=self.formula_constraints,
                lifecycle_root=self.lifecycle_root,
            )
            context = tuple(
                private_snapshots[assignment.researcher_id] + shared_snapshot
            )
            sub_round_id = f"{safe_round_id}--{assignment.researcher_id}"
            result = loop.run_round(
                task=assignment.task,
                researcher_id=assignment.researcher_id,
                researcher=researchers[assignment.researcher_id],
                factor_builder=factor_builder,
                reviewer=reviewer,
                evaluator=evaluator,
                relevant_memory=context,
                analyst=analyst,
                memory_store=None,
                round_id=sub_round_id,
                existing_formulas=existing_formulas,
            )
            results.append(result)

        # Persist memory only after all proposal contexts have been frozen and used.
        if memory_store is not None:
            for result in results:
                ledger_path = Path(result.ledger_path)
                with ledger_path.open("r", encoding="utf-8") as handle:
                    for line in handle:
                        if not line.strip():
                            continue
                        event = json.loads(line)
                        if event.get("event_type") != "memory_updated":
                            continue
                        payload = dict(event["payload"])
                        payload["source_experiment_ids"] = tuple(
                            payload.get("source_experiment_ids", ())
                        )
                        payload["evidence_refs"] = tuple(
                            payload.get("evidence_refs", ())
                        )
                        memory_store.append(ResearchMemoryEntry(**payload))

        return MultiAgentRoundResult(
            round_id=chosen_round_id,
            researcher_count=len(assignments),
            total_candidate_budget=total_candidate_budget,
            total_evaluation_budget=total_evaluation_budget,
            researcher_results=tuple(results),
        )
