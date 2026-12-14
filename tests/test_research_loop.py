import json
from pathlib import Path

from alpha_research.core.research_loop import ResearchLoop, ResearchLoopLimits
from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchMemoryEntry,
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
                target_definition=task.target_definition,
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
    def review(self, hypothesis, candidate):
        return ReviewDecision(
            candidate_id=candidate.candidate_id,
            reviewer_id="reviewer-1",
            status="accept",
            rationale="The mechanism is explicit and the formula is valid.",
        )


class RejectReviewer:
    def review(self, hypothesis, candidate):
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



def test_research_loop_persists_analyst_memory(tmp_path):
    from alpha_research.memory.store import MemoryStore

    class MemoryAnalyst:
        def analyze(self, hypothesis, candidate, review, metrics, round_id):
            return ResearchMemoryEntry(
                memory_id="MEM-001",
                owner_id=candidate.researcher_id,
                visibility="private",
                entry_type="lesson",
                content="Short-term reversal should be conditioned on abnormal selling.",
                source_experiment_ids=(round_id,),
            )

    evaluator = CountingEvaluator()
    memory_store = MemoryStore(tmp_path / "memory")
    loop = ResearchLoop(artifact_root=tmp_path / "experiments")
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=StubFactorBuilder(),
        reviewer=AcceptReviewer(),
        evaluator=evaluator,
        analyst=MemoryAnalyst(),
        memory_store=memory_store,
        round_id="round-memory",
    )

    assert result.memory_update_count == 1
    memories = memory_store.retrieve("researcher-a", "abnormal selling")
    assert [entry.memory_id for entry in memories] == ["MEM-001"]
    assert memory_store.retrieve("researcher-b", "abnormal selling") == []



def test_static_invalid_formula_is_rejected_before_reviewer(tmp_path):
    class InvalidFormulaBuilder:
        def construct(self, hypothesis, researcher_id):
            return [
                FactorCandidate(
                    candidate_id="C-INVALID",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula="mystery(close)",
                )
            ]

    class CountingReviewer:
        def __init__(self):
            self.calls = 0

        def review(self, hypothesis, candidate):
            self.calls += 1
            return AcceptReviewer().review(hypothesis, candidate)

    reviewer = CountingReviewer()
    evaluator = CountingEvaluator()
    loop = ResearchLoop(artifact_root=tmp_path)
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=InvalidFormulaBuilder(),
        reviewer=reviewer,
        evaluator=evaluator,
        round_id="round-invalid",
    )
    assert result.invalid_count == 1
    assert result.evaluation_attempt_count == 0
    assert reviewer.calls == 0
    assert evaluator.calls == 0


def test_seed_pool_duplicate_is_rejected_before_reviewer(tmp_path):
    class CountingReviewer:
        def __init__(self):
            self.calls = 0

        def review(self, hypothesis, candidate):
            self.calls += 1
            return AcceptReviewer().review(hypothesis, candidate)

    reviewer = CountingReviewer()
    evaluator = CountingEvaluator()
    loop = ResearchLoop(artifact_root=tmp_path)
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=StubFactorBuilder(),
        reviewer=reviewer,
        evaluator=evaluator,
        existing_formulas=("rank(close / delay(close, 5) - 1)",),
        round_id="round-duplicate",
    )
    assert result.invalid_count == 1
    assert reviewer.calls == 0
    assert evaluator.calls == 0


def test_failed_evaluation_consumes_evaluation_attempt_budget(tmp_path):
    class FailingEvaluator:
        def __init__(self):
            self.calls = 0

        def evaluate(self, candidate):
            self.calls += 1
            raise RuntimeError("simulated evaluator failure")

    class TwoCandidateBuilder:
        def construct(self, hypothesis, researcher_id):
            return [
                FactorCandidate(
                    candidate_id=f"C-FAIL-{i}",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula=f"rank(close / delay(close, {i}) - 1)",
                )
                for i in (5, 6)
            ]

    evaluator = FailingEvaluator()
    loop = ResearchLoop(
        artifact_root=tmp_path,
        limits=ResearchLoopLimits(
            max_hypotheses=1,
            max_candidates=2,
            max_evaluations=1,
        ),
    )
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=TwoCandidateBuilder(),
        reviewer=AcceptReviewer(),
        evaluator=evaluator,
        round_id="round-evaluation-budget",
    )
    assert evaluator.calls == 1
    assert result.evaluation_attempt_count == 1
    assert result.evaluated_count == 0
    assert result.evaluation_failure_count == 1



def test_hypothesis_cannot_change_research_task_target(tmp_path):
    class WrongTargetResearcher:
        def propose(self, task, relevant_memory):
            hypothesis = StubResearcher().propose(task, relevant_memory)[0]
            return [
                HypothesisCard(
                    hypothesis_id=hypothesis.hypothesis_id,
                    task_id=hypothesis.task_id,
                    title=hypothesis.title,
                    economic_mechanism=hypothesis.economic_mechanism,
                    expected_direction=hypothesis.expected_direction,
                    target_definition="close(t+6) / close(t+1) - 1",
                    falsification_criteria=hypothesis.falsification_criteria,
                    novelty_claim=hypothesis.novelty_claim,
                )
            ]

    loop = ResearchLoop(artifact_root=tmp_path)
    try:
        loop.run_round(
            task=make_task(),
            researcher_id="researcher-a",
            researcher=WrongTargetResearcher(),
            factor_builder=StubFactorBuilder(),
            reviewer=AcceptReviewer(),
            evaluator=CountingEvaluator(),
            round_id="round-wrong-target",
        )
    except ValueError as exc:
        assert "changes the task target definition" in str(exc)
    else:
        raise AssertionError("hypothesis target mismatch must be rejected")


def test_candidate_cannot_change_hypothesis_expected_direction(tmp_path):
    class WrongDirectionBuilder:
        def construct(self, hypothesis, researcher_id):
            return [
                FactorCandidate(
                    candidate_id="C-WRONG-DIR",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula="rank(close)",
                    expected_direction=-hypothesis.expected_direction,
                )
            ]

    loop = ResearchLoop(artifact_root=tmp_path)
    try:
        loop.run_round(
            task=make_task(),
            researcher_id="researcher-a",
            researcher=StubResearcher(),
            factor_builder=WrongDirectionBuilder(),
            reviewer=AcceptReviewer(),
            evaluator=CountingEvaluator(),
            round_id="round-wrong-direction",
        )
    except ValueError as exc:
        assert "changes its hypothesis direction" in str(exc)
    else:
        raise AssertionError("candidate direction mismatch must be rejected")



def test_reviewer_revision_is_revalidated_and_re_evaluated(tmp_path):
    class RevisingBuilder:
        def __init__(self):
            self.revision_calls = 0

        def construct(self, hypothesis, researcher_id):
            return [
                FactorCandidate(
                    candidate_id="C-REV",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula="rank(close)",
                    expected_direction=hypothesis.expected_direction,
                )
            ]

        def revise(self, hypothesis, candidate, decision, researcher_id):
            self.revision_calls += 1
            assert decision.required_changes == ("Add a short-term change term.",)
            return FactorCandidate(
                candidate_id=candidate.candidate_id,
                hypothesis_id=candidate.hypothesis_id,
                researcher_id=researcher_id,
                formula="rank(close / delay(close, 5) - 1)",
                expected_direction=candidate.expected_direction,
                rationale="Adds the requested short-term price change.",
            )

    class ReviseThenAccept:
        def __init__(self):
            self.calls = 0

        def review(self, hypothesis, candidate):
            self.calls += 1
            if self.calls == 1:
                return ReviewDecision(
                    candidate_id=candidate.candidate_id,
                    reviewer_id="reviewer",
                    status="revise",
                    rationale="The first formula does not express the mechanism.",
                    required_changes=("Add a short-term change term.",),
                )
            return ReviewDecision(
                candidate_id=candidate.candidate_id,
                reviewer_id="reviewer",
                status="accept",
                rationale="The revised formula matches the hypothesis.",
            )

    class CapturingEvaluator:
        def __init__(self):
            self.formulas = []

        def evaluate(self, candidate):
            self.formulas.append(candidate.formula)
            return [MetricValue(name="mean_rank_ic", value=0.01, sample_size=100)]

    builder = RevisingBuilder()
    reviewer = ReviseThenAccept()
    evaluator = CapturingEvaluator()
    loop = ResearchLoop(artifact_root=tmp_path)
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=builder,
        reviewer=reviewer,
        evaluator=evaluator,
        round_id="round-revision-success",
    )

    assert builder.revision_calls == 1
    assert reviewer.calls == 2
    assert result.revision_request_count == 1
    assert result.revise_count == 0
    assert result.evaluated_count == 1
    assert evaluator.formulas == ["rank(close / delay(close, 5) - 1)"]

    ledger = tmp_path / "round-revision-success" / "ledger.jsonl"
    events = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert sum(event["event_type"] == "candidate_revised" for event in events) == 1
    assert sum(event["event_type"] == "review_decision" for event in events) == 2


def test_invalid_revision_is_not_sent_to_reviewer_or_evaluator(tmp_path):
    class InvalidRevisionBuilder:
        def construct(self, hypothesis, researcher_id):
            return [
                FactorCandidate(
                    candidate_id="C-INVALID-REV",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula="rank(close)",
                )
            ]

        def revise(self, hypothesis, candidate, decision, researcher_id):
            return FactorCandidate(
                candidate_id=candidate.candidate_id,
                hypothesis_id=candidate.hypothesis_id,
                researcher_id=researcher_id,
                formula="mystery(close)",
                expected_direction=candidate.expected_direction,
            )

    class AlwaysRevise:
        def __init__(self):
            self.calls = 0

        def review(self, hypothesis, candidate):
            self.calls += 1
            return ReviewDecision(
                candidate_id=candidate.candidate_id,
                reviewer_id="reviewer",
                status="revise",
                rationale="Change the formula.",
                required_changes=("Use an approved formula operator.",),
            )

    reviewer = AlwaysRevise()
    evaluator = CountingEvaluator()
    loop = ResearchLoop(artifact_root=tmp_path)
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=InvalidRevisionBuilder(),
        reviewer=reviewer,
        evaluator=evaluator,
        round_id="round-invalid-revision",
    )

    assert reviewer.calls == 1
    assert result.revision_request_count == 1
    assert result.revise_count == 1
    assert result.invalid_count == 1
    assert result.evaluated_count == 0
    assert evaluator.calls == 0


def test_revision_budget_is_enforced(tmp_path):
    class NeverCallRevisionBuilder:
        def __init__(self):
            self.revision_calls = 0

        def construct(self, hypothesis, researcher_id):
            return [
                FactorCandidate(
                    candidate_id="C-NO-REVISION",
                    hypothesis_id=hypothesis.hypothesis_id,
                    researcher_id=researcher_id,
                    formula="rank(close)",
                )
            ]

        def revise(self, hypothesis, candidate, decision, researcher_id):
            self.revision_calls += 1
            raise AssertionError("revision budget should stop before this call")

    class AlwaysRevise:
        def review(self, hypothesis, candidate):
            return ReviewDecision(
                candidate_id=candidate.candidate_id,
                reviewer_id="reviewer",
                status="revise",
                rationale="Please revise.",
                required_changes=("Change the formula.",),
            )

    builder = NeverCallRevisionBuilder()
    loop = ResearchLoop(
        artifact_root=tmp_path,
        limits=ResearchLoopLimits(max_revisions_per_candidate=0),
    )
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=builder,
        reviewer=AlwaysRevise(),
        evaluator=CountingEvaluator(),
        round_id="round-revision-budget",
    )
    assert builder.revision_calls == 0
    assert result.revision_request_count == 1
    assert result.revise_count == 1
    assert result.evaluated_count == 0



def test_lifecycle_record_is_persisted_after_successful_evaluation(tmp_path):
    from alpha_research.factor.lifecycle import (
        lifecycle_record_path,
        load_lifecycle_record,
    )

    lifecycle_root = tmp_path / "lifecycle"
    loop = ResearchLoop(
        artifact_root=tmp_path / "experiments",
        lifecycle_root=lifecycle_root,
    )
    result = loop.run_round(
        task=make_task(),
        researcher_id="researcher-a",
        researcher=StubResearcher(),
        factor_builder=StubFactorBuilder(),
        reviewer=AcceptReviewer(),
        evaluator=CountingEvaluator(),
        round_id="round-lifecycle-persist",
    )

    record_path = lifecycle_record_path(lifecycle_root, "C-001")
    assert record_path.exists()
    record = load_lifecycle_record(record_path)
    assert record.factor_id == "C-001"
    assert record.formula == "rank(close / delay(close, 5) - 1)"
    assert record.status == "PROVISIONAL"
    assert record.birth_period_end == make_task().data_as_of
    assert record.observations == ()

    events = [
        json.loads(line)
        for line in Path(result.ledger_path).read_text(encoding="utf-8").splitlines()
    ]
    lifecycle_events = [
        event for event in events
        if event["event_type"] == "factor_lifecycle_initialized"
    ]
    assert len(lifecycle_events) == 1
    assert lifecycle_events[0]["payload"]["record_path"] == str(record_path)


def test_lifecycle_id_collision_does_not_overwrite_existing_record(tmp_path):
    lifecycle_root = tmp_path / "lifecycle"
    first_loop = ResearchLoop(
        artifact_root=tmp_path / "experiments",
        lifecycle_root=lifecycle_root,
    )
    second_loop = ResearchLoop(
        artifact_root=tmp_path / "experiments",
        lifecycle_root=lifecycle_root,
    )
    for round_id in ("round-lifecycle-first", "round-lifecycle-second"):
        try:
            (first_loop if round_id.endswith("first") else second_loop).run_round(
                task=make_task(),
                researcher_id="researcher-a",
                researcher=StubResearcher(),
                factor_builder=StubFactorBuilder(),
                reviewer=AcceptReviewer(),
                evaluator=CountingEvaluator(),
                round_id=round_id,
            )
        except FileExistsError as exc:
            assert "lifecycle record already exists" in str(exc)
            assert round_id.endswith("second")
        else:
            assert round_id.endswith("first")
