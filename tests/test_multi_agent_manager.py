from __future__ import annotations

import json

from alpha_research.core.multi_agent import ResearcherProfile
from alpha_research.core.multi_agent_manager import MultiAgentResearchManager
from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchMemoryEntry,
    ResearchTask,
    ReviewDecision,
)
from alpha_research.memory.store import MemoryStore


class StubResearcher:
    def __init__(self, researcher_id, seen_memory):
        self.researcher_id = researcher_id
        self.seen_memory = seen_memory

    def propose(self, task, relevant_memory):
        self.seen_memory[self.researcher_id] = {
            item.memory_id for item in relevant_memory
        }
        return [
            HypothesisCard(
                hypothesis_id=f"{self.researcher_id}-H1",
                task_id=task.task_id,
                title=f"{self.researcher_id} hypothesis",
                economic_mechanism="A distinct market mechanism may predict returns.",
                expected_direction=1,
                target_definition=task.target_definition,
                falsification_criteria=("The effect is absent in validation.",),
                novelty_claim="A specialization-specific hypothesis.",
            )
        ]


class StubBuilder:
    def __init__(self, force_duplicate=False):
        self.force_duplicate = force_duplicate

    def construct(self, hypothesis, researcher_id):
        lookback = (
            5
            if self.force_duplicate or researcher_id == "r-reversal"
            else 10
        )
        return [
            FactorCandidate(
                candidate_id=f"{researcher_id}-C1",
                hypothesis_id=hypothesis.hypothesis_id,
                researcher_id=researcher_id,
                formula=f"rank(close / delay(close, {lookback}) - 1)",
                expected_direction=hypothesis.expected_direction,
            )
        ]


class AcceptReviewer:
    def review(self, hypothesis, candidate):
        return ReviewDecision(
            candidate_id=candidate.candidate_id,
            reviewer_id="reviewer",
            status="accept",
            rationale="The hypothesis and candidate are aligned.",
        )


class StubEvaluator:
    def evaluate(self, candidate):
        return [MetricValue(name="mean_rank_ic", value=0.01)]


class SharedMemoryAnalyst:
    def analyze(self, hypothesis, candidate, review, metrics, round_id):
        return ResearchMemoryEntry(
            memory_id=f"NEW-{candidate.candidate_id}",
            owner_id="team",
            visibility="shared",
            entry_type="lesson",
            content="short-horizon factor research result from this round",
            source_experiment_ids=(round_id,),
        )


def memory(memory_id, owner_id, visibility, content):
    return ResearchMemoryEntry(
        memory_id=memory_id,
        owner_id=owner_id,
        visibility=visibility,
        entry_type="lesson",
        content=content,
        source_experiment_ids=("seed-round",),
    )


def test_manager_freezes_shared_context_and_isolates_private_memory(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    store.append(
        memory(
            "SHARED-BASE",
            "team",
            "shared",
            "short-horizon factor research baseline",
        )
    )
    store.append(
        memory(
            "PRIVATE-R",
            "r-reversal",
            "private",
            "short-horizon factor research reversal",
        )
    )
    store.append(
        memory(
            "PRIVATE-M",
            "r-momentum",
            "private",
            "short-horizon factor research momentum",
        )
    )
    seen_memory = {}
    researchers = {
        "r-reversal": StubResearcher("r-reversal", seen_memory),
        "r-momentum": StubResearcher("r-momentum", seen_memory),
    }
    profiles = (
        ResearcherProfile(
            researcher_id="r-reversal",
            specialization="reversal",
            scope_tags=("reversal",),
            research_brief="Study temporary price pressure and reversal.",
        ),
        ResearcherProfile(
            researcher_id="r-momentum",
            specialization="momentum",
            scope_tags=("momentum",),
            research_brief="Study information diffusion and momentum.",
        ),
    )
    task = ResearchTask(
        task_id="T-MA",
        research_question="short-horizon factor research",
        scope=("reversal", "momentum"),
        data_as_of="2019-12-31",
        budget_id="B-MA",
    )

    result = MultiAgentResearchManager(
        artifact_root=tmp_path / "experiments"
    ).run_round(
        task,
        profiles,
        researchers,
        StubBuilder(),
        AcceptReviewer(),
        StubEvaluator(),
        total_candidate_budget=4,
        total_evaluation_budget=3,
        memory_store=store,
        analyst=SharedMemoryAnalyst(),
        round_id="multi-round-001",
    )

    assert seen_memory == {
        "r-reversal": {"PRIVATE-R", "SHARED-BASE"},
        "r-momentum": {"PRIVATE-M", "SHARED-BASE"},
    }
    assert result.researcher_count == 2
    assert result.candidate_count == 2
    assert result.evaluated_count == 2
    assert result.memory_update_count == 2
    assert result.requested_scope_count == 2
    assert result.assigned_scope_count == 2
    assert result.assigned_scope_coverage == 1.0
    assert result.covered_scope_count == 2
    assert result.scope_coverage == 1.0
    assert result.unique_formula_count == 2
    assert result.duplicate_formula_count == 0
    assert result.cross_researcher_duplicate_formula_count == 0
    assert result.candidate_budget_utilization == 0.5
    assert result.evaluation_budget_utilization == 2 / 3
    assert [item.candidate_budget for item in result.researcher_summaries] == [2, 2]
    assert [item.evaluation_budget for item in result.researcher_summaries] == [2, 1]
    assert [item.unique_formula_count for item in result.researcher_summaries] == [1, 1]

    # Shared writes from either researcher become visible only after the full round.
    shared_after = store.retrieve(
        owner_id="r-reversal",
        query="short-horizon factor research result",
        limit=10,
        include_private=False,
        include_shared=True,
    )
    shared_ids = {entry.memory_id for entry in shared_after}
    assert {"SHARED-BASE", "NEW-r-reversal-C1", "NEW-r-momentum-C1"} <= shared_ids

    for item in result.researcher_results:
        events = [
            json.loads(line)
            for line in open(item.ledger_path, encoding="utf-8")
            if line.strip()
        ]
        context_event = next(
            event for event in events
            if event["event_type"] == "memory_context_loaded"
        )
        context_ids = {
            memory_item["memory_id"]
            for memory_item in context_event["payload"]
        }
        assert "SHARED-BASE" in context_ids
        assert "NEW-r-reversal-C1" not in context_ids
        assert "NEW-r-momentum-C1" not in context_ids



def test_manager_reports_cross_researcher_formula_duplicates(tmp_path):
    profiles = (
        ResearcherProfile(
            researcher_id="r-reversal",
            specialization="reversal",
            scope_tags=("reversal",),
            research_brief="Study temporary price pressure and reversal.",
        ),
        ResearcherProfile(
            researcher_id="r-momentum",
            specialization="momentum",
            scope_tags=("momentum",),
            research_brief="Study information diffusion and momentum.",
        ),
    )
    task = ResearchTask(
        task_id="T-DUP",
        research_question="short-horizon factor research",
        scope=("reversal", "momentum"),
        data_as_of="2019-12-31",
        budget_id="B-DUP",
    )
    result = MultiAgentResearchManager(
        artifact_root=tmp_path / "experiments"
    ).run_round(
        task,
        profiles,
        {
            "r-reversal": StubResearcher("r-reversal", {}),
            "r-momentum": StubResearcher("r-momentum", {}),
        },
        StubBuilder(force_duplicate=True),
        AcceptReviewer(),
        StubEvaluator(),
        total_candidate_budget=2,
        total_evaluation_budget=2,
        round_id="duplicate-round",
    )

    assert result.unique_formula_count == 1
    assert result.duplicate_formula_count == 1
    assert result.cross_researcher_duplicate_formula_count == 1
    assert [item.duplicate_formula_count for item in result.researcher_summaries] == [
        0,
        0,
    ]
