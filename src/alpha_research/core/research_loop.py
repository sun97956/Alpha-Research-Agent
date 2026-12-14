"""Minimal single-round research orchestration without a model-runtime dependency."""
from __future__ import annotations

import ast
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
from alpha_research.factor.lifecycle import (
    FactorLifecycleRecord,
    lifecycle_record_path,
    save_lifecycle_record,
)
from alpha_research.factor.validation import FormulaConstraints, validate_formula
from alpha_research.memory.store import MemoryStore
from alpha_research.storage.journal import JsonlJournal


@dataclass(frozen=True)
class ResearchLoopLimits:
    max_hypotheses: int = 4
    max_candidates: int = 12
    max_evaluations: int = 12
    max_revisions_per_candidate: int = 1

    def __post_init__(self) -> None:
        if self.max_hypotheses < 1:
            raise ValueError("max_hypotheses must be positive")
        if self.max_candidates < 1:
            raise ValueError("max_candidates must be positive")
        if self.max_evaluations < 0:
            raise ValueError("max_evaluations cannot be negative")
        if self.max_revisions_per_candidate < 0:
            raise ValueError("max_revisions_per_candidate cannot be negative")


@dataclass(frozen=True)
class ResearchRoundResult:
    round_id: str
    hypothesis_count: int
    candidate_count: int
    accepted_count: int
    revise_count: int
    revision_request_count: int
    rejected_count: int
    evaluation_attempt_count: int
    evaluated_count: int
    memory_update_count: int
    invalid_count: int
    evaluation_failure_count: int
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
        formula_constraints: FormulaConstraints | None = None,
        lifecycle_root: str | Path | None = None,
    ) -> None:
        self.artifact_root = Path(artifact_root)
        self.limits = limits or ResearchLoopLimits()
        self.formula_constraints = formula_constraints or FormulaConstraints()
        self.lifecycle_root = (
            Path(lifecycle_root)
            if lifecycle_root is not None
            else self.artifact_root / "lifecycles"
        )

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
        existing_formulas: Sequence[str] = (),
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
        revision_request_count = 0
        rejected_count = 0
        evaluation_attempt_count = 0
        evaluated_count = 0
        evaluation_failure_count = 0
        invalid_count = 0
        memory_count = 0
        known_formula_keys = {
            _formula_key(formula) for formula in existing_formulas if formula.strip()
        }
        seen_formula_keys: set[str] = set()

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
                if hypothesis.target_definition != task.target_definition:
                    raise ValueError(
                        f"hypothesis {hypothesis.hypothesis_id} changes the task target definition"
                    )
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
                    if candidate.expected_direction != hypothesis.expected_direction:
                        raise ValueError(
                            f"candidate {candidate.candidate_id} changes its hypothesis direction"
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
                formula_key = _formula_key(candidate.formula)
                if formula_key in known_formula_keys or formula_key in seen_formula_keys:
                    invalid_count += 1
                    journal.append(
                        "candidate_static_rejected",
                        {
                            "candidate_id": candidate.candidate_id,
                            "reason": "duplicate_formula",
                        },
                    )
                    continue
                seen_formula_keys.add(formula_key)

                validation = validate_formula(
                    candidate.formula,
                    constraints=self.formula_constraints,
                    allow_static_sector=False,
                )
                if not validation.accepted:
                    invalid_count += 1
                    journal.append(
                        "candidate_static_rejected",
                        {
                            "candidate_id": candidate.candidate_id,
                            "reason": "formula_validation_failed",
                            "operator_count": validation.operator_count,
                            "reasons": list(validation.reasons),
                        },
                    )
                    continue

                originating_hypothesis = hypothesis_by_id[candidate.hypothesis_id]
                revision_attempts = 0
                while True:
                    try:
                        decision = reviewer.review(originating_hypothesis, candidate)
                    finally:
                        record_runtime("reviewer", reviewer)
                    if decision.candidate_id != candidate.candidate_id:
                        raise ValueError("review decision candidate_id does not match candidate")
                    journal.append(
                        "review_decision",
                        {
                            "decision": decision,
                            "revision_attempt": revision_attempts,
                        },
                    )
                    if decision.status != "revise":
                        break
                    revision_request_count += 1
                    revise_method = getattr(factor_builder, "revise", None)
                    if (
                        not callable(revise_method)
                        or revision_attempts >= self.limits.max_revisions_per_candidate
                    ):
                        journal.append(
                            "revision_stopped",
                            {
                                "candidate_id": candidate.candidate_id,
                                "attempts": revision_attempts,
                                "reason": (
                                    "revision_method_unavailable"
                                    if not callable(revise_method)
                                    else "revision_budget_exhausted"
                                ),
                                "required_changes": list(decision.required_changes),
                            },
                        )
                        break
                    revised_candidate = revise_method(
                        originating_hypothesis,
                        candidate,
                        decision,
                        researcher_id,
                    )
                    record_runtime("factor_builder_revision", factor_builder)
                    if revised_candidate.candidate_id != candidate.candidate_id:
                        raise ValueError("revised candidate must preserve candidate_id")
                    if revised_candidate.hypothesis_id != candidate.hypothesis_id:
                        raise ValueError("revised candidate must preserve hypothesis_id")
                    if revised_candidate.researcher_id != researcher_id:
                        raise ValueError("revised candidate must preserve researcher_id")
                    if revised_candidate.expected_direction != candidate.expected_direction:
                        raise ValueError("revised candidate must preserve expected_direction")
                    revised_validation = validate_formula(
                        revised_candidate.formula,
                        constraints=self.formula_constraints,
                        allow_static_sector=False,
                    )
                    if not revised_validation.accepted:
                        invalid_count += 1
                        journal.append(
                            "candidate_revision_rejected",
                            {
                                "candidate_id": candidate.candidate_id,
                                "revision_attempt": revision_attempts + 1,
                                "reasons": list(revised_validation.reasons),
                            },
                        )
                        break
                    revised_key = _formula_key(revised_candidate.formula)
                    if revised_key in known_formula_keys or (
                        revised_key in seen_formula_keys and revised_key != formula_key
                    ):
                        invalid_count += 1
                        journal.append(
                            "candidate_revision_rejected",
                            {
                                "candidate_id": candidate.candidate_id,
                                "revision_attempt": revision_attempts + 1,
                                "reason": "duplicate_formula",
                            },
                        )
                        break
                    journal.append(
                        "candidate_revised",
                        {
                            "previous_candidate": candidate,
                            "revised_candidate": revised_candidate,
                            "revision_attempt": revision_attempts + 1,
                            "required_changes": list(decision.required_changes),
                        },
                    )
                    seen_formula_keys.discard(formula_key)
                    candidate = revised_candidate
                    formula_key = revised_key
                    seen_formula_keys.add(formula_key)
                    revision_attempts += 1

                if decision.status == "revise":
                    revise_count += 1
                    continue
                if decision.status == "reject":
                    rejected_count += 1
                    continue
                accepted_count += 1

                if evaluation_attempt_count >= self.limits.max_evaluations:
                    journal.append(
                        "evaluation_skipped_budget",
                        {"candidate_id": candidate.candidate_id},
                    )
                    continue

                evaluation_attempt_count += 1
                try:
                    metrics = list(evaluator.evaluate(candidate))
                except Exception as exc:
                    evaluation_failure_count += 1
                    journal.append(
                        "candidate_evaluation_failed",
                        {
                            "candidate_id": candidate.candidate_id,
                            "error_type": type(exc).__name__,
                            "message": str(exc),
                        },
                    )
                    continue
                evaluated_count += 1
                journal.append(
                    "candidate_evaluated",
                    {
                        "candidate_id": candidate.candidate_id,
                        "metrics": metrics,
                    },
                )
                lifecycle_record = FactorLifecycleRecord(
                    factor_id=candidate.candidate_id,
                    formula=candidate.formula,
                    born_at=candidate.submitted_at,
                    birth_period_end=task.data_as_of,
                    expected_direction=candidate.expected_direction,
                )
                lifecycle_path = lifecycle_record_path(
                    self.lifecycle_root,
                    candidate.candidate_id,
                )
                if lifecycle_path.exists():
                    raise FileExistsError(
                        "factor lifecycle record already exists for "
                        f"{candidate.candidate_id}: {lifecycle_path}"
                    )
                save_lifecycle_record(lifecycle_record, lifecycle_path)
                journal.append(
                    "factor_lifecycle_initialized",
                    {
                        "factor_id": candidate.candidate_id,
                        "formula": candidate.formula,
                        "status": lifecycle_record.status,
                        "born_at": lifecycle_record.born_at,
                        "birth_period_end": lifecycle_record.birth_period_end,
                        "expected_direction": lifecycle_record.expected_direction,
                        "record_path": str(lifecycle_path),
                        "reason": "review_accepted_and_deterministic_evaluation_completed",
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
                revision_request_count=revision_request_count,
                rejected_count=rejected_count,
                evaluation_attempt_count=evaluation_attempt_count,
                evaluated_count=evaluated_count,
                memory_update_count=memory_count,
                invalid_count=invalid_count,
                evaluation_failure_count=evaluation_failure_count,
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



def _formula_key(formula: str) -> str:
    """Canonicalize formula syntax so whitespace-only variants are duplicates."""
    try:
        return ast.dump(ast.parse(formula, mode="eval"), include_attributes=False)
    except SyntaxError:
        return formula.strip()
