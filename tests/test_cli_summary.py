import json

import pytest

from scripts.run_multi_agent_round import _write_json_atomic as write_multi_summary
from scripts.run_single_agent_round import _write_json_atomic as write_single_summary


@pytest.mark.parametrize(
    "writer",
    [write_single_summary, write_multi_summary],
    ids=["single-agent", "multi-agent"],
)
def test_summary_writer_atomically_persists_json(tmp_path, writer):
    destination = tmp_path / "nested" / "summary.json"
    payload = {
        "round_id": "round-001",
        "candidate_count": 3,
        "research_question": "短期反转",
    }

    writer(destination, payload)

    assert json.loads(destination.read_text(encoding="utf-8")) == payload
    assert not destination.with_suffix(".json.tmp").exists()


def test_summary_writer_rejects_non_finite_json(tmp_path):
    destination = tmp_path / "summary.json"

    with pytest.raises(ValueError, match="Out of range float values"):
        write_single_summary(destination, {"metric": float("nan")})

    assert not destination.exists()
