import json

from alpha_research.core.research_loop import ResearchLoop, ResearchLoopLimits
from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchTask,
    ReviewDecision,
)


class StubResearcher:
    def propose(self, task, relevant_memory):
        return [
            HypothesisCard(
                hypothesis_id="H-001",
                task_id=task.task_id,
                title="Short-term reversal after abnormal selling",
                economic_mechanism="Temporary selling pressure may reverse.",
                expected_direction=1,
                target_definition="Forward 20-trading-day return",
                falsification_criteria=("The effect is absent in the next validation block.",),
                novelty_claim="Condition reversal on unusually high trading activity.",
            )
        ]


class StubFactorBuilder:
    def construct(self, hypothesis, researcher_id):
        return [
            FactorCandidate(
                candidate_id="C-001",
                hypothesis_id=hypothesis.hypothesis_id,
                researcher_id=researcher_id,
                formula="rank(close / delay(close, 5) - 1)",
                expected_direction=hypothesis.expected_direction,
            )
        ]


class AcceptReviewer:
    def review(self, candidate):
        return ReviewDecision(
            candidate_id=candidate.candidate_id,
            reviewer_id="reviewer-1",
            status="accept",
            rationale="The mechanism is explicit and the formula is valid.",
        )


class RejectReviewer:
    def review(self, candidate):
        return ReviewDecision(
            candidate_id=candidate.candidate_id,
            reviewer_id="reviewer-1",
            status="reject",
            rationale="The proposed mechanism is not falsifiable.",
            concerns=("No clear economic channel.",),
        )


class CountingEvaluator:
    def __init__(self):
        self.calls = 0

    def evaluate(self, candidate):
        self.calls += 1
        return [MetricValue(name="mean_rank_ic", value=0.012, sample_size=100)]


def make_task():
    return ResearchTask(
        task_id="T-001",
        research_question="Does temporary selling pressure predict short-horizon reversal?",
        scope=("reversal",),
        data_as_of="2019-12-31",
        budget_id="B-001",
    )


def test_research_loop_records_full_candidate_lifecycle(tmp_path):
    evaluator = CountingEvaluator()
    loop = ResearchLoop(
        artifact_root=tmp_path,
        limits=ResearchLoopLimits(max_hypotheses=2, max_candidates=4, max_evaluations=2),
    )
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=StubFactorBuilder(),
        reviewer=AcceptReviewer(),
        evaluator=evaluator,
        round_id="round-001",
    )

    assert result.hypothesis_count == 1
    assert result.candidate_count == 1
    assert result.accepted_count == 1
    assert result.evaluated_count == 1
    assert evaluator.calls == 1

    events = [
        json.loads(line)
        for line in (tmp_path / "round-001" / "ledger.jsonl").read_text().splitlines()
    ]
    event_types = [event["event_type"] for event in events]
    assert "hypotheses_proposed" in event_types
    assert "candidate_registered" in event_types
    assert "review_decision" in event_types
    assert "candidate_evaluated" in event_types
    assert event_types[-1] == "round_completed"


def test_rejected_candidate_is_not_evaluated(tmp_path):
    evaluator = CountingEvaluator()
    loop = ResearchLoop(artifact_root=tmp_path)
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=StubFactorBuilder(),
        reviewer=RejectReviewer(),
        evaluator=evaluator,
        round_id="round-rejected",
    )
    assert result.rejected_count == 1
    assert result.evaluated_count == 0
    assert evaluator.calls == 0


def test_candidate_generation_budget_is_enforced(tmp_path):
    class TwoCandidateBuilder:
        def construct(self, hypothesis, researcher_id):
            return [
                FactorCandidate(
                    candidate_id=f"C-{i}",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula=f"rank(close / delay(close, {i}) - 1)",
                )
                for i in (1, 2)
            ]

    loop = ResearchLoop(
        artifact_root=tmp_path,
        limits=ResearchLoopLimits(max_hypotheses=1, max_candidates=1, max_evaluations=1),
    )
    evaluator = CountingEvaluator()
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=TwoCandidateBuilder(),
        reviewer=AcceptReviewer(),
        evaluator=evaluator,
        round_id="round-budget",
    )
    assert result.candidate_count == 1
    assert result.evaluated_count == 1
