"""OpenCode-backed implementations of quantitative research roles.

Every role must return strict JSON mapped into V2 dataclasses. Numerical
factor metrics are never requested from or accepted from the language model.
"""
from __future__ import annotations

import inspect
import json
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from alpha_research.agents.opencode_cli import OpenCodeCLI, parse_json_response
from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchMemoryEntry,
    ResearchTask,
    ReviewDecision,
)
from alpha_research.factor import formula_engine
from alpha_research.factor.catalog import SeedFactor, seed_catalog_to_prompt


def _string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"model JSON field {field_name!r} must be a non-empty string")
    return value


def _string_tuple(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"model JSON field {field_name!r} must be an array of strings")
    return tuple(item for item in value if item.strip())


def _signed_direction(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in (-1, 1):
        raise ValueError(f"model JSON field {field_name!r} must be -1 or +1")
    return int(value)


def _list_payload(value: Any, key: str) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        value = value.get(key)
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"model response must be a JSON array or an object containing {key!r}")
    return value


def _run_json(cli: OpenCodeCLI, agent: str, payload: dict[str, Any], instruction: str) -> Any:
    prompt = (
        instruction
        + "\n\nINPUT (JSON):\n"
        + json.dumps(payload, ensure_ascii=False, default=str)
        + "\n\nReturn only the JSON object or array. Do not add Markdown or explanations."
    )
    run = cli.run(prompt=prompt, agent=agent)
    return parse_json_response(run.text)


class OpenCodeResearcher:
    """Propose falsifiable hypothesis cards from a task and retrieved memory."""

    def __init__(
        self,
        cli: OpenCodeCLI,
        agent: str = "quant-researcher",
        max_hypotheses: int = 4,
        seed_factors: Sequence[SeedFactor] = (),
    ) -> None:
        if max_hypotheses < 1:
            raise ValueError("max_hypotheses must be positive")
        self.cli = cli
        self.agent = agent
        self.max_hypotheses = max_hypotheses
        self.seed_factors = tuple(seed_factors)

    def propose(
        self,
        task: ResearchTask,
        relevant_memory: Sequence[ResearchMemoryEntry],
    ) -> list[HypothesisCard]:
        payload = {
            "task": asdict(task),
            "relevant_memory": [asdict(item) for item in relevant_memory],
            "seed_factor_catalog": seed_catalog_to_prompt(self.seed_factors),
            "hypothesis_budget": self.max_hypotheses,
            "required_fields": [
                "title",
                "economic_mechanism",
                "expected_direction",
                "falsification_criteria",
                "novelty_claim",
                "evidence_refs",
            ],
        }
        data = _run_json(
            self.cli,
            self.agent,
            payload,
            (
                "You are a quantitative equity factor researcher. Propose distinct, "
                "economically grounded and falsifiable hypotheses for the assigned "
                "research question. Use the seed-factor catalog to understand the "
                "current pool, identify gaps and propose non-duplicative research "
                "directions. Use only facts supplied in the input. Do not claim "
                "that any hypothesis has empirical support unless the input contains "
                "that evidence. expected_direction must be +1 or -1 relative to the "
                "provided target. Use the exact target_definition supplied in the task; "
                "do not change the label horizon or return convention. Each hypothesis "
                "must include at least one concrete falsification criterion. Return at "
                "most the stated budget of cards."
            ),
        )
        records = _list_payload(data, "hypotheses")
        if len(records) > self.max_hypotheses:
            raise ValueError("researcher exceeded max_hypotheses")
        hypotheses: list[HypothesisCard] = []
        for index, item in enumerate(records, start=1):
            hypotheses.append(
                HypothesisCard(
                    hypothesis_id=f"{task.task_id}-H{index:02d}",
                    task_id=task.task_id,
                    title=_string(item.get("title"), "title"),
                    economic_mechanism=_string(
                        item.get("economic_mechanism"), "economic_mechanism"
                    ),
                    expected_direction=_signed_direction(
                        item.get("expected_direction"), "expected_direction"
                    ),
                    target_definition=task.target_definition,
                    falsification_criteria=_string_tuple(
                        item.get("falsification_criteria"), "falsification_criteria"
                    ),
                    novelty_claim=_string(item.get("novelty_claim"), "novelty_claim"),
                    evidence_refs=_string_tuple(item.get("evidence_refs", []), "evidence_refs"),
                )
            )
        return hypotheses


class OpenCodeFactorBuilder:
    """Translate one approved hypothesis into formula candidates."""

    def __init__(
        self,
        cli: OpenCodeCLI,
        agent: str = "factor-builder",
        max_candidates_per_hypothesis: int = 3,
        seed_factors: Sequence[SeedFactor] = (),
    ) -> None:
        if max_candidates_per_hypothesis < 1:
            raise ValueError("max_candidates_per_hypothesis must be positive")
        self.cli = cli
        self.agent = agent
        self.max_candidates_per_hypothesis = max_candidates_per_hypothesis
        self.seed_factors = tuple(seed_factors)

    def construct(
        self,
        hypothesis: HypothesisCard,
        researcher_id: str,
    ) -> list[FactorCandidate]:
        payload = {
            "hypothesis": asdict(hypothesis),
            "researcher_id": researcher_id,
            "seed_factor_catalog": seed_catalog_to_prompt(self.seed_factors),
            "candidate_budget": self.max_candidates_per_hypothesis,
            "formula_language": {
                "fields": list(formula_engine.FIELDS),
                "allowed_operator_signatures": {
                    name: str(inspect.signature(function))
                    for name, function in sorted(formula_engine.OPS.items())
                    if name not in {"rank_sector", "sector_mean"}
                },
                "operator_limit": 15,
                "rolling_window_limit": 252,
                "static_sector_operators_enabled": False,
                "requirements": [
                    "Use only the listed fields and approved formula operators.",
                    "Do not use current/static sector operators.",
                    "Do not use future data or negative shifts.",
                    "Keep formulas interpretable and avoid unnecessary complexity.",
                    "Do not claim measured IC or backtest results.",
                ],
            },
            "required_fields": ["formula", "parent_factor_ids", "method_tags", "rationale"],
        }
        data = _run_json(
            self.cli,
            self.agent,
            payload,
            (
                "You are a factor-construction specialist. Convert the supplied "
                "economic hypothesis and seed-factor catalog into candidate formulas. "
                "You may refine or combine known factors, but do not copy a seed formula "
                "unchanged. Cite seed factor IDs in parent_factor_ids when used. Each "
                "formula must express the mechanism rather than optimize an unseen metric. Return "
                "no more than the candidate budget. Output a JSON array of candidates."
            ),
        )
        records = _list_payload(data, "candidates")
        if len(records) > self.max_candidates_per_hypothesis:
            raise ValueError("factor builder exceeded max_candidates_per_hypothesis")
        candidates: list[FactorCandidate] = []
        known_parent_ids = {factor.factor_id for factor in self.seed_factors}
        for index, item in enumerate(records, start=1):
            direction = _signed_direction(
                item.get("expected_direction", hypothesis.expected_direction),
                "expected_direction",
            )
            if direction != hypothesis.expected_direction:
                raise ValueError(
                    "candidate expected_direction must match its predeclared hypothesis"
                )
            parent_factor_ids = _string_tuple(
                item.get("parent_factor_ids", []), "parent_factor_ids"
            )
            if known_parent_ids and any(
                parent_id not in known_parent_ids for parent_id in parent_factor_ids
            ):
                raise ValueError(
                    "candidate references a parent factor outside the supplied seed catalog"
                )
            candidates.append(
                FactorCandidate(
                    candidate_id=f"{hypothesis.hypothesis_id}-C{index:02d}",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula=_string(item.get("formula"), "formula"),
                    parent_factor_ids=parent_factor_ids,
                    method_tags=_string_tuple(item.get("method_tags", []), "method_tags"),
                    expected_direction=hypothesis.expected_direction,
                    rationale=_string(item.get("rationale"), "rationale"),
                )
            )
        return candidates


    def revise(
        self,
        hypothesis: HypothesisCard,
        candidate: FactorCandidate,
        decision: ReviewDecision,
        researcher_id: str,
    ) -> FactorCandidate:
        """Revise one candidate using actionable reviewer feedback."""
        if decision.candidate_id != candidate.candidate_id:
            raise ValueError("review decision does not belong to candidate")
        if decision.status != "revise" or not decision.required_changes:
            raise ValueError("revision requires a revise decision with required_changes")
        payload = {
            "hypothesis": asdict(hypothesis),
            "candidate": asdict(candidate),
            "review_decision": asdict(decision),
            "researcher_id": researcher_id,
            "formula_language": {
                "fields": list(formula_engine.FIELDS),
                "allowed_operator_signatures": {
                    name: str(inspect.signature(function))
                    for name, function in sorted(formula_engine.OPS.items())
                    if name not in {"rank_sector", "sector_mean"}
                },
                "operator_limit": 15,
                "rolling_window_limit": 252,
                "static_sector_operators_enabled": False,
            },
            "requirements": [
                "Address every actionable required_change.",
                "Preserve the original economic hypothesis and expected direction.",
                "Preserve candidate_id, hypothesis_id, and researcher_id.",
                "Return a complete revised formula, not a patch.",
                "Do not claim empirical performance or invent backtest results.",
                "Use only approved fields and operators; do not use future data.",
            ],
        }
        data = _run_json(
            self.cli,
            self.agent,
            payload,
            (
                "You are revising a quantitative factor candidate after skeptical review. "
                "Make the smallest principled change that addresses the review. Do not "
                "change the research hypothesis to justify the formula. Return one JSON "
                "object with formula, parent_factor_ids, method_tags, rationale, and "
                "expected_direction."
            ),
        )
        if not isinstance(data, dict):
            raise ValueError("factor revision response must be a JSON object")
        direction = _signed_direction(
            data.get("expected_direction", candidate.expected_direction),
            "expected_direction",
        )
        if direction != candidate.expected_direction:
            raise ValueError("revision changed the predeclared expected direction")
        return FactorCandidate(
            candidate_id=candidate.candidate_id,
            hypothesis_id=candidate.hypothesis_id,
            researcher_id=researcher_id,
            formula=_string(data.get("formula"), "formula"),
            parent_factor_ids=_string_tuple(
                data.get("parent_factor_ids", list(candidate.parent_factor_ids)),
                "parent_factor_ids",
            ),
            method_tags=_string_tuple(
                data.get("method_tags", list(candidate.method_tags)),
                "method_tags",
            ),
            expected_direction=direction,
            rationale=_string(data.get("rationale"), "rationale"),
        )


class OpenCodeReviewer:
    """Review a candidate before any numerical evaluation is run."""

    def __init__(
        self,
        cli: OpenCodeCLI,
        reviewer_id: str = "opencode-reviewer",
        agent: str = "factor-reviewer",
    ) -> None:
        self.cli = cli
        self.reviewer_id = reviewer_id
        self.agent = agent

    def review(
        self,
        hypothesis: HypothesisCard,
        candidate: FactorCandidate,
    ) -> ReviewDecision:
        if candidate.hypothesis_id != hypothesis.hypothesis_id:
            raise ValueError("candidate does not belong to the supplied hypothesis")
        payload = {
            "hypothesis": asdict(hypothesis),
            "candidate": asdict(candidate),
        }
        data = _run_json(
            self.cli,
            self.agent,
            payload,
            (
                "You are a skeptical quantitative research reviewer. Compare the "
                "candidate formula against its originating hypothesis and economic "
                "mechanism. You do not have backtest "
                "results and must not invent them. Check mechanism alignment, "
                "falsifiability, formula clarity, redundancy concerns visible from "
                "the supplied context, and avoidable complexity. Return one JSON "
                "object with status accept, revise, or reject; rationale; concerns; "
                "and required_changes. If status is revise, required_changes must "
                "contain actionable items."
            ),
        )
        if not isinstance(data, dict):
            raise ValueError("reviewer response must be a JSON object")
        status = data.get("status")
        if status not in ("accept", "revise", "reject"):
            raise ValueError("reviewer status must be accept, revise, or reject")
        return ReviewDecision(
            candidate_id=candidate.candidate_id,
            reviewer_id=self.reviewer_id,
            status=status,
            rationale=_string(data.get("rationale"), "rationale"),
            concerns=_string_tuple(data.get("concerns", []), "concerns"),
            required_changes=_string_tuple(
                data.get("required_changes", []), "required_changes"
            ),
        )


class OpenCodeResultAnalyst:
    """Convert deterministic measurements into evidence-linked memory updates."""

    def __init__(
        self,
        cli: OpenCodeCLI,
        agent: str = "result-analyst",
        default_visibility: str = "private",
    ) -> None:
        if default_visibility not in ("private", "shared"):
            raise ValueError("default_visibility must be private or shared")
        self.cli = cli
        self.agent = agent
        self.default_visibility = default_visibility

    def analyze(
        self,
        hypothesis: HypothesisCard,
        candidate: FactorCandidate,
        review: ReviewDecision,
        metrics: Sequence[MetricValue],
        round_id: str,
    ) -> ResearchMemoryEntry | None:
        payload = {
            "hypothesis": asdict(hypothesis),
            "candidate": asdict(candidate),
            "review": asdict(review),
            "deterministic_metrics": [asdict(item) for item in metrics],
            "round_id": round_id,
        }
        data = _run_json(
            self.cli,
            self.agent,
            payload,
            (
                "You are a quantitative research result analyst. Interpret only the "
                "deterministic measurements supplied. Separate observed facts from "
                "possible mechanisms. Do not infer causal proof from correlation and "
                "do not invent metrics. Decide whether a reusable memory entry is "
                "worth storing. Return JSON with store (boolean), visibility "
                "(private/shared), entry_type (success/failure/warning/lesson), "
                "content, and evidence_refs. If no useful lesson is supported, set "
                "store=false."
            ),
        )
        if not isinstance(data, dict):
            raise ValueError("result analyst response must be a JSON object")
        should_store = data.get("store")
        if not isinstance(should_store, bool):
            raise ValueError("result analyst store field must be boolean")
        if not should_store:
            return None
        visibility = data.get("visibility", self.default_visibility)
        if visibility not in ("private", "shared"):
            raise ValueError("memory visibility must be private or shared")
        entry_type = data.get("entry_type")
        if entry_type not in ("success", "failure", "warning", "lesson"):
            raise ValueError("unsupported evidence-backed memory entry_type")
        return ResearchMemoryEntry(
            memory_id=f"{round_id}:{candidate.candidate_id}:lesson",
            owner_id=candidate.researcher_id if visibility == "private" else "shared",
            visibility=visibility,
            entry_type=entry_type,
            content=_string(data.get("content"), "content"),
            source_experiment_ids=(round_id,),
            evidence_refs=_string_tuple(data.get("evidence_refs", []), "evidence_refs"),
        )
