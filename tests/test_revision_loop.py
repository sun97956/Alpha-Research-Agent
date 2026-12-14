import json

from alpha_research.core.research_loop import ResearchLoop, ResearchLoopLimits
from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchTask,
    ReviewDecision,
)


class Researcher:
    def propose(self, task, relevant_memory):
        return [HypothesisCard(
            hypothesis_id="H-REV",
            task_id=task.task_id,
            title="Reversal after selling pressure",
            economic_mechanism="Temporary selling pressure may reverse.",
            expected_direction=1,
            target_definition=task.target_definition,
            falsification_criteria=("No effect in validation.",),
            novelty_claim="Condition on abnormal selling.",
        )]


class RevisableBuilder:
    def __init__(self):
        self.revisions = 0

    def construct(self, hypothesis, researcher_id):
        return [FactorCandidate(
            candidate_id="C-REV",
            hypothesis_id=hypothesis.hypothesis_id,
            researcher_id=researcher_id,
            formula="rank(close / delay(close, 5) - 1)",
            expected_direction=hypothesis.expected_direction,
        )]

    def revise(self, hypothesis, candidate, decision, researcher_id):
        self.revisions += 1
        assert decision.required_changes == ("Use a 10-day lookback.",)
        return FactorCandidate(
            candidate_id=candidate.candidate_id,
            hypothesis_id=candidate.hypothesis_id,
            researcher_id=researcher_id,
            formula="rank(close / delay(close, 10) - 1)",
            expected_direction=candidate.expected_direction,
            rationale="Applied reviewer-requested lookback.",
        )


class ReviseThenAccept:
    def __init__(self):
        self.calls = 0
        self.reviewed_formulas = []

    def review(self, hypothesis, candidate):
        self.calls += 1
        self.reviewed_formulas.append(candidate.formula)
        if self.calls == 1:
            return ReviewDecision(
                candidate_id=candidate.candidate_id,
                reviewer_id="reviewer",
                status="revise",
                rationale="Lookback should match the proposed mechanism.",
                required_changes=("Use a 10-day lookback.",),
            )
        return ReviewDecision(
            candidate_id=candidate.candidate_id,
            reviewer_id="reviewer",
            status="accept",
            rationale="Revision addresses the concern.",
        )


class Evaluator:
    def evaluate(self, candidate):
        assert "10" in candidate.formula
        return [MetricValue(name="mean_rank_ic", value=0.01)]


def test_reviewer_revision_is_resubmitted_and_rechecked(tmp_path):
    builder = RevisableBuilder()
    reviewer = ReviseThenAccept()
    task = ResearchTask(
        task_id="T-REV",
        research_question="Does selling pressure predict reversal?",
        scope=("reversal",),
        data_as_of="2016-12-31",
        budget_id="B-REV",
    )
    loop = ResearchLoop(
        artifact_root=tmp_path,
        limits=ResearchLoopLimits(max_revisions_per_candidate=1),
    )
    result = loop.run_round(
        task=task,
        researcher_id="researcher",
        researcher=Researcher(),
        factor_builder=builder,
        reviewer=reviewer,
        evaluator=Evaluator(),
        round_id="revision-round",
    )

    assert builder.revisions == 1
    assert reviewer.calls == 2
    assert reviewer.reviewed_formulas == [
        "rank(close / delay(close, 5) - 1)",
        "rank(close / delay(close, 10) - 1)",
    ]
    assert result.accepted_count == 1
    assert result.revise_count == 0
    assert result.evaluated_count == 1

    events = [
        json.loads(line)
        for line in (tmp_path / "revision-round" / "ledger.jsonl").read_text().splitlines()
    ]
    event_types = [event["event_type"] for event in events]
    assert "candidate_revised" in event_types
    assert event_types.count("review_decision") == 2
    lifecycle_events = [event for event in events if event["event_type"] == "factor_lifecycle_initialized"]
    assert len(lifecycle_events) == 1
    assert lifecycle_events[0]["payload"]["status"] == "PROVISIONAL"
    assert lifecycle_events[0]["payload"]["birth_period_end"] == "2016-12-31"


def test_revision_budget_prevents_unbounded_loop(tmp_path):
    class AlwaysRevise:
        def review(self, hypothesis, candidate):
            return ReviewDecision(
                candidate_id=candidate.candidate_id,
                reviewer_id="reviewer",
                status="revise",
                rationale="Needs another change.",
                required_changes=("Simplify formula.",),
            )

    builder = RevisableBuilder()
    task = ResearchTask(
        task_id="T-LIMIT",
        research_question="Test bounded revision.",
        scope=("test",),
        data_as_of="2016-12-31",
        budget_id="B-LIMIT",
    )
    loop = ResearchLoop(
        artifact_root=tmp_path,
        limits=ResearchLoopLimits(max_revisions_per_candidate=1),
    )
    result = loop.run_round(
        task=task,
        researcher_id="researcher",
        researcher=Researcher(),
        factor_builder=builder,
        reviewer=AlwaysRevise(),
        evaluator=Evaluator(),
        round_id="revision-limit",
    )
    assert builder.revisions == 1
    assert result.revise_count == 1
    assert result.evaluated_count == 0
