from dataclasses import asdict

import pytest

from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchMemoryEntry,
    ReviewDecision,
    ResearchTask,
)


def test_hypothesis_requires_falsification_criterion():
    with pytest.raises(ValueError, match="falsification"):
        HypothesisCard(
            hypothesis_id="H-001",
            task_id="T-001",
            title="Short-term reversal",
            economic_mechanism="Temporary liquidity pressure reverses.",
            expected_direction=1,
            target_definition="Forward 20-trading-day return",
            falsification_criteria=(),
            novelty_claim="Condition on abnormal turnover.",
        )


def test_expected_direction_must_be_signed():
    with pytest.raises(ValueError, match="expected_direction"):
        HypothesisCard(
            hypothesis_id="H-001",
            task_id="T-001",
            title="Hypothesis",
            economic_mechanism="Mechanism",
            expected_direction=0,
            target_definition="Forward return",
            falsification_criteria=("No positive effect out of sample",),
            novelty_claim="Conditioning interaction",
        )


def test_candidate_formula_hash_is_stable():
    candidate = FactorCandidate(
        candidate_id="C-001",
        hypothesis_id="H-001",
        researcher_id="researcher-a",
        formula="rank(close / delay(close, 5) - 1)",
    )
    assert candidate.formula_sha256 == FactorCandidate(
        candidate_id="C-002",
        hypothesis_id="H-001",
        researcher_id="researcher-b",
        formula="rank(close / delay(close, 5) - 1)",
    ).formula_sha256


def test_review_revision_requires_changes():
    with pytest.raises(ValueError, match="required_changes"):
        ReviewDecision(
            candidate_id="C-001",
            reviewer_id="reviewer",
            status="revise",
            rationale="The economic mechanism is not sufficiently precise.",
        )


def test_memory_lesson_requires_experiment_evidence():
    with pytest.raises(ValueError, match="source experiment"):
        ResearchMemoryEntry(
            memory_id="M-001",
            owner_id="researcher-a",
            visibility="private",
            entry_type="lesson",
            content="This transformation was unstable.",
            source_experiment_ids=(),
        )


def test_metric_rejects_infinite_value():
    with pytest.raises(ValueError, match="finite"):
        MetricValue(name="rank_ic", value=float("inf"))


def test_research_task_requires_scope():
    with pytest.raises(ValueError, match="scope"):
        ResearchTask(
            task_id="T-001",
            research_question="Can liquidity pressure predict returns?",
            scope=(),
            data_as_of="2019-12-31",
            budget_id="B-001",
        )
