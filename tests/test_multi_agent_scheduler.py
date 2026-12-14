import pytest

from alpha_research.core.multi_agent import (
    MultiAgentScheduler,
    ResearcherProfile,
)
from alpha_research.core.schemas import ResearchTask


def task():
    return ResearchTask(
        task_id="T-MULTI",
        research_question="Find economically grounded short-horizon factors.",
        scope=("reversal", "momentum", "liquidity"),
        data_as_of="2019-12-31",
        budget_id="B-MULTI",
        context_refs=("seed-pool-v1",),
    )


def profiles():
    return (
        ResearcherProfile(
            researcher_id="researcher-reversal",
            specialization="behavioral reversal",
            scope_tags=("reversal",),
            research_brief="Study temporary price pressure and delayed correction.",
            context_refs=("reversal-literature",),
        ),
        ResearcherProfile(
            researcher_id="researcher-momentum",
            specialization="momentum",
            scope_tags=("momentum",),
            research_brief="Study information diffusion and underreaction.",
        ),
        ResearcherProfile(
            researcher_id="researcher-liquidity",
            specialization="liquidity",
            scope_tags=("liquidity",),
            research_brief="Study liquidity shocks and compensation for illiquidity.",
        ),
    )


def test_scheduler_assigns_distinct_scopes_and_private_memory_owners():
    assignments = MultiAgentScheduler().schedule(
        task(),
        profiles(),
        total_candidate_budget=10,
        total_evaluation_budget=7,
    )

    assert [item.task.scope for item in assignments] == [
        ("reversal",),
        ("momentum",),
        ("liquidity",),
    ]
    assert [item.private_memory_owner_id for item in assignments] == [
        "researcher-reversal",
        "researcher-momentum",
        "researcher-liquidity",
    ]
    assert assignments[0].task.context_refs == (
        "seed-pool-v1",
        "reversal-literature",
    )
    assert "temporary price pressure" in assignments[0].task.research_question
    assert [item.budget.max_candidates for item in assignments] == [4, 3, 3]
    assert [item.budget.max_evaluations for item in assignments] == [3, 2, 2]


def test_scheduler_rejects_overlapping_or_unassigned_scopes():
    overlapping = (
        ResearcherProfile("r1", "reversal", ("reversal",), "Study reversal."),
        ResearcherProfile("r2", "mixed", ("reversal", "momentum"), "Study both."),
    )
    with pytest.raises(ValueError, match="multiple researchers"):
        MultiAgentScheduler().schedule(
            task(),
            overlapping,
            total_candidate_budget=4,
            total_evaluation_budget=4,
        )

    missing = (
        ResearcherProfile("r1", "reversal", ("reversal",), "Study reversal."),
        ResearcherProfile("r2", "momentum", ("momentum",), "Study momentum."),
    )
    with pytest.raises(ValueError, match="no researcher assignment"):
        MultiAgentScheduler().schedule(
            task(),
            missing,
            total_candidate_budget=4,
            total_evaluation_budget=4,
        )


def test_scheduler_rejects_unknown_scopes_and_insufficient_budget():
    unknown = (
        ResearcherProfile("r1", "reversal", ("unknown",), "Study reversal."),
    )
    with pytest.raises(ValueError, match="unknown scopes"):
        MultiAgentScheduler().schedule(
            task(),
            unknown,
            total_candidate_budget=2,
            total_evaluation_budget=2,
        )

    with pytest.raises(ValueError, match="at least one slot per researcher"):
        MultiAgentScheduler().schedule(
            task(),
            profiles(),
            total_candidate_budget=2,
            total_evaluation_budget=2,
        )
