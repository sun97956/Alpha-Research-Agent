import json

from alpha_research.factor.pool_export import (
    build_candidate_pool_report,
    export_candidate_pool_report,
)


def event(event_type, payload, round_id="round-export"):
    return {
        "event_id": f"{event_type}-{payload.get('candidate_id', 'x')}",
        "round_id": round_id,
        "event_type": event_type,
        "payload": payload,
    }


def test_candidate_pool_export_only_includes_accepted_evaluated_candidates(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    events = [
        event(
            "hypothesis_registered",
            {
                "hypothesis_id": "H-01",
                "title": "Liquidity reversal",
                "economic_mechanism": "Temporary liquidity pressure may reverse.",
            },
        ),
        event(
            "candidate_registered",
            {
                "candidate_id": "C-01",
                "hypothesis_id": "H-01",
                "researcher_id": "researcher-a",
                "formula": "rank(close)",
                "expected_direction": 1,
                "method_tags": ["conditioning"],
                "parent_factor_ids": ["G0-01"],
                "rationale": "Measures the proposed mechanism.",
            },
        ),
        event(
            "review_decision",
            {
                "candidate_id": "C-01",
                "status": "accept",
                "rationale": "The mechanism and formula align.",
                "concerns": [],
            },
        ),
        event(
            "candidate_evaluated",
            {
                "candidate_id": "C-01",
                "metrics": [
                    {"name": "directional_mean_rank_ic", "value": 0.012},
                    {"name": "coverage", "value": 0.96},
                ],
            },
        ),
        event(
            "candidate_registered",
            {
                "candidate_id": "C-02",
                "hypothesis_id": "H-01",
                "researcher_id": "researcher-a",
                "formula": "rank(volume)",
                "expected_direction": 1,
            },
        ),
        event(
            "review_decision",
            {
                "candidate_id": "C-02",
                "status": "reject",
                "rationale": "The formula does not express the hypothesis.",
            },
        ),
        event(
            "candidate_registered",
            {
                "candidate_id": "C-03",
                "hypothesis_id": "H-01",
                "researcher_id": "researcher-a",
                "formula": "rank(high)",
                "expected_direction": 1,
            },
        ),
        event(
            "review_decision",
            {
                "candidate_id": "C-03",
                "status": "accept",
                "rationale": "Plausible but no evaluation ran.",
            },
        ),
    ]
    ledger.write_text(
        "\n".join(json.dumps(row) for row in events) + "\n",
        encoding="utf-8",
    )

    report = build_candidate_pool_report(ledger)
    assert report["实验轮次"] == "round-export"
    assert report["候选数"] == 1
    assert report["排除原因"] == {
        "C-02": "review_reject",
        "C-03": "not_evaluated",
    }
    factor = report["因子"][0]
    assert factor["种群编号"] == "C-01"
    assert factor["状态"] == "待人工冻结"
    assert factor["评测"]["directional_mean_rank_ic"] == 0.012
    assert factor["父因子"] == ["G0-01"]


def test_candidate_pool_export_writes_json(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text(
        json.dumps(
            event(
                "round_completed",
                {"round_id": "round-empty"},
                round_id="round-empty",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    output = export_candidate_pool_report(ledger, tmp_path / "out" / "pool.json")
    assert output.exists()
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["因子"] == []
    assert len(payload["来源账本SHA256"]) == 64



def test_candidate_pool_export_uses_latest_revision_and_wrapped_review(tmp_path):
    ledger = tmp_path / "ledger-revision.jsonl"
    original = {
        "candidate_id": "C-REV",
        "hypothesis_id": "H-REV",
        "researcher_id": "researcher-a",
        "formula": "rank(close)",
        "expected_direction": 1,
        "method_tags": ["reversal"],
        "parent_factor_ids": ["G0-01"],
        "rationale": "Initial formula.",
    }
    revised = {
        **original,
        "formula": "rank(close / delay(close, 5) - 1)",
        "rationale": "Adds the required short-term change term.",
    }
    events = [
        event("hypothesis_registered", {
            "hypothesis_id": "H-REV",
            "title": "Short-term reversal",
            "economic_mechanism": "Temporary price pressure may reverse.",
        }),
        event("candidate_registered", original),
        event("review_decision", {
            "decision": {
                "candidate_id": "C-REV",
                "status": "revise",
                "rationale": "The first formula does not express the mechanism.",
                "required_changes": ["Add a short-term change term."],
            },
            "revision_attempt": 0,
        }),
        event("candidate_revised", {
            "previous_candidate": original,
            "revised_candidate": revised,
            "revision_attempt": 1,
            "required_changes": ["Add a short-term change term."],
        }),
        event("review_decision", {
            "decision": {
                "candidate_id": "C-REV",
                "status": "accept",
                "rationale": "The revised formula expresses the proposed mechanism.",
            },
            "revision_attempt": 1,
        }),
        event("candidate_evaluated", {
            "candidate_id": "C-REV",
            "metrics": [{"name": "directional_mean_rank_ic", "value": 0.01}],
        }),
    ]
    ledger.write_text(
        "\n".join(json.dumps(row) for row in events) + "\n",
        encoding="utf-8",
    )

    report = build_candidate_pool_report(ledger)
    assert report["候选数"] == 1
    assert report["因子"][0]["公式"] == revised["formula"]
    assert report["因子"][0]["经济意义"] == revised["rationale"]
    assert report["因子"][0]["Reviewer"]["状态"] == "accept"
