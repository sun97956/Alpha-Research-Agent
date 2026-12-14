from types import SimpleNamespace

import pytest

from alpha_research.agents.opencode_roles import (
    OpenCodeFactorBuilder,
    OpenCodeResearcher,
    OpenCodeResultAnalyst,
    OpenCodeReviewer,
)
from alpha_research.core.schemas import (
    FactorCandidate,
    HypothesisCard,
    MetricValue,
    ResearchTask,
    ReviewDecision,
)
from alpha_research.factor.catalog import SeedFactor


class StubCLI:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def run(self, prompt, agent):
        self.calls.append((prompt, agent))
        return SimpleNamespace(text=self.responses.pop(0))


def make_task():
    return ResearchTask(
        task_id="T-OPENCODE",
        research_question="Does temporary selling pressure predict short-term reversal?",
        scope=("reversal",),
        data_as_of="2019-12-31",
        budget_id="B-001",
    )


def make_hypothesis():
    return HypothesisCard(
        hypothesis_id="T-OPENCODE-H01",
        task_id="T-OPENCODE",
        title="Liquidity-pressure reversal",
        economic_mechanism="Temporary order-flow pressure may reverse.",
        expected_direction=1,
        target_definition=make_task().target_definition,
        falsification_criteria=("No positive Rank IC in validation.",),
        novelty_claim="Condition reversal on abnormal turnover.",
    )


def make_candidate():
    return FactorCandidate(
        candidate_id="C-001",
        hypothesis_id="T-OPENCODE-H01",
        researcher_id="researcher-a",
        formula="rank(close / delay(close, 5) - 1)",
        expected_direction=1,
    )


def test_opencode_researcher_maps_json_to_hypothesis_cards():
    cli = StubCLI(
        [
            (
                '[{"title":"Liquidity reversal",'
                '"economic_mechanism":"Temporary selling pressure may reverse.",'
                '"expected_direction":1,'
                '"target_definition":"Forward 20-day return",'
                '"falsification_criteria":["No positive IC in validation."],'
                '"novelty_claim":"Condition on abnormal selling.",'
                '"evidence_refs":[]}]'
            )
        ]
    )
    researcher = OpenCodeResearcher(cli)
    hypotheses = researcher.propose(make_task(), [])
    assert len(hypotheses) == 1
    assert hypotheses[0].hypothesis_id == "T-OPENCODE-H01"
    assert hypotheses[0].expected_direction == 1
    assert cli.calls[0][1] == "quant-researcher"


def test_opencode_researcher_rejects_boolean_direction():
    cli = StubCLI(
        [
            (
                '[{"title":"Liquidity reversal",'
                '"economic_mechanism":"Mechanism.",'
                '"expected_direction":true,'
                '"target_definition":"Forward 20-day return",'
                '"falsification_criteria":["Falsifier."],'
                '"novelty_claim":"New condition."}]'
            )
        ]
    )
    with pytest.raises(ValueError, match="expected_direction"):
        OpenCodeResearcher(cli).propose(make_task(), [])


def test_opencode_factor_builder_uses_hypothesis_direction():
    cli = StubCLI(
        [
            (
                '[{"formula":"rank(close / delay(close, 5) - 1)",'
                '"parent_factor_ids":["F-01"],'
                '"method_tags":["conditioning"],'
                '"expected_direction":1,'
                '"rationale":"Captures the proposed reversal channel."}]'
            )
        ]
    )
    candidates = OpenCodeFactorBuilder(cli).construct(make_hypothesis(), "researcher-a")
    assert len(candidates) == 1
    assert candidates[0].candidate_id == "T-OPENCODE-H01-C01"
    assert candidates[0].expected_direction == 1


def test_opencode_factor_builder_rejects_direction_drift():
    cli = StubCLI(
        [
            (
                '[{"formula":"rank(close)",'
                '"expected_direction":-1,'
                '"rationale":"Direction was changed."}]'
            )
        ]
    )
    with pytest.raises(ValueError, match="must match"):
        OpenCodeFactorBuilder(cli).construct(make_hypothesis(), "researcher-a")


def test_opencode_reviewer_maps_review_decision():
    cli = StubCLI(
        [
            '{"status":"revise","rationale":"Formula does not isolate the condition.",'
            '"concerns":["The formula is unconditional."],'
            '"required_changes":["Add a condition based on abnormal selling."]}'
        ]
    )
    decision = OpenCodeReviewer(cli).review(make_hypothesis(), make_candidate())
    assert decision.status == "revise"
    assert decision.candidate_id == "C-001"
    assert decision.required_changes


def test_opencode_result_analyst_creates_evidence_linked_memory():
    cli = StubCLI(
        [
            '{"store":true,"visibility":"private","entry_type":"lesson",'
            '"content":"The tested formula needs a conditioning variable.",'
            '"evidence_refs":["candidate:C-001","metric:mean_rank_ic"]}'
        ]
    )
    analyst = OpenCodeResultAnalyst(cli)
    entry = analyst.analyze(
        make_hypothesis(),
        make_candidate(),
        ReviewDecision(
            candidate_id="C-001",
            reviewer_id="reviewer",
            status="accept",
            rationale="Mechanism is plausible.",
        ),
        [MetricValue(name="mean_rank_ic", value=0.01)],
        "round-001",
    )
    assert entry is not None
    assert entry.source_experiment_ids == ("round-001",)
    assert entry.owner_id == "researcher-a"


def test_opencode_result_analyst_can_skip_memory():
    cli = StubCLI(['{"store":false,"content":"","evidence_refs":[]}'])
    analyst = OpenCodeResultAnalyst(cli)
    entry = analyst.analyze(
        make_hypothesis(),
        make_candidate(),
        ReviewDecision(
            candidate_id="C-001",
            reviewer_id="reviewer",
            status="accept",
            rationale="Accepted.",
        ),
        [],
        "round-002",
    )
    assert entry is None



def test_opencode_factor_builder_rejects_unknown_seed_parent_id():
    cli = StubCLI(
        [
            (
                '[{"formula":"rank(close)",'
                '"parent_factor_ids":["F-UNKNOWN"],'
                '"rationale":"Refines a seed factor."}]'
            )
        ]
    )
    builder = OpenCodeFactorBuilder(
        cli,
        seed_factors=(
            SeedFactor(
                factor_id="F-01",
                formula="rank(close)",
            ),
        ),
    )
    with pytest.raises(ValueError, match="outside the supplied seed catalog"):
        builder.construct(make_hypothesis(), "researcher-a")


def test_opencode_researcher_receives_seed_catalog_in_prompt():
    cli = StubCLI(
        [
            (
                '[{"title":"Liquidity reversal",'
                '"economic_mechanism":"Temporary selling pressure may reverse.",'
                '"expected_direction":1,'
                '"falsification_criteria":["No positive IC in validation."],'
                '"novelty_claim":"Condition on abnormal selling."}]'
            )
        ]
    )
    researcher = OpenCodeResearcher(
        cli,
        seed_factors=(
            SeedFactor(
                factor_id="F-01",
                formula="rank(close)",
                family="reversal",
                economic_meaning="Short-term price reversal.",
            ),
        ),
    )
    researcher.propose(make_task(), [])
    assert "F-01" in cli.calls[0][0]
