import json

import pytest

from alpha_research.factor.lifecycle import (
    lifecycle_record_path,
    load_lifecycle_record,
)
from scripts import initialize_factor_lifecycle_pool


def write_pool(path):
    path.write_text(
        json.dumps(
            {
                "因子": [
                    {
                        "种群编号": "G0-01",
                        "公式": "rank(close)",
                        "预期符号": -1,
                        "状态": "在池",
                    },
                    {
                        "种群编号": "G0-02",
                        "公式": "rank(volume)",
                        "预期符号": 1,
                        "状态": "在池",
                    },
                    {
                        "种群编号": "G0-03",
                        "公式": "rank(open)",
                        "预期符号": 1,
                        "状态": "淘汰",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_initializer_creates_records_for_active_factors_only(tmp_path, monkeypatch):
    pool = tmp_path / "pool.json"
    records = tmp_path / "lifecycle-records"
    write_pool(pool)

    monkeypatch.setattr(
        "sys.argv",
        [
            "initialize_factor_lifecycle_pool.py",
            "--candidate-pool",
            str(pool),
            "--records-dir",
            str(records),
        ],
    )

    assert initialize_factor_lifecycle_pool.main() == 0
    first = load_lifecycle_record(lifecycle_record_path(records, "G0-01"))
    second = load_lifecycle_record(lifecycle_record_path(records, "G0-02"))
    report = json.loads(
        (records / "initialization_report.json").read_text(encoding="utf-8")
    )

    assert first.status == "PROVISIONAL"
    assert first.expected_direction == -1
    assert first.birth_period_end == "2015-12-31"
    assert second.expected_direction == 1
    assert not lifecycle_record_path(records, "G0-03").exists()
    assert report["factor_count"] == 2
    assert report["cohort_freeze_semantics"].startswith("birth_period_end is")


def test_initializer_refuses_to_overwrite_existing_records(tmp_path, monkeypatch):
    pool = tmp_path / "pool.json"
    records = tmp_path / "lifecycle-records"
    write_pool(pool)
    records.mkdir()
    original = lifecycle_record_path(records, "G0-01")
    original.write_text("preserve-me", encoding="utf-8")

    monkeypatch.setattr(
        "sys.argv",
        [
            "initialize_factor_lifecycle_pool.py",
            "--candidate-pool",
            str(pool),
            "--records-dir",
            str(records),
        ],
    )

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        initialize_factor_lifecycle_pool.main()

    assert original.read_text(encoding="utf-8") == "preserve-me"


def test_initializer_rejects_empty_active_pool(tmp_path, monkeypatch):
    pool = tmp_path / "empty.json"
    pool.write_text(json.dumps({"因子": []}), encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        [
            "initialize_factor_lifecycle_pool.py",
            "--candidate-pool",
            str(pool),
            "--records-dir",
            str(tmp_path / "records"),
        ],
    )

    with pytest.raises(ValueError, match="contains no factors"):
        initialize_factor_lifecycle_pool.main()


def test_initializer_can_include_nonactive_candidate_rows(tmp_path, monkeypatch):
    pool = tmp_path / "candidates.json"
    records = tmp_path / "candidate-lifecycles"
    write_pool(pool)

    monkeypatch.setattr(
        "sys.argv",
        [
            "initialize_factor_lifecycle_pool.py",
            "--candidate-pool",
            str(pool),
            "--records-dir",
            str(records),
            "--include-nonactive",
        ],
    )

    assert initialize_factor_lifecycle_pool.main() == 0
    candidate = load_lifecycle_record(lifecycle_record_path(records, "G0-03"))
    report = json.loads(
        (records / "initialization_report.json").read_text(encoding="utf-8")
    )

    assert candidate.status == "PROVISIONAL"
    assert report["factor_count"] == 3
    assert report["include_nonactive"] is True
