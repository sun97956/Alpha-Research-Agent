import pytest

from alpha_research.evaluation.comparison import (
    eligible_validation_rows,
    select_matched_factor_ids,
)


def rows():
    return [
        {
            "factor_id": "F-03",
            "n_valid_days": 220,
            "coverage": 0.95,
            "directional_mean_rank_ic": 0.02,
        },
        {
            "factor_id": "F-02",
            "n_valid_days": 220,
            "coverage": 0.95,
            "directional_mean_rank_ic": 0.02,
        },
        {
            "factor_id": "F-01",
            "n_valid_days": 20,
            "coverage": 0.99,
            "directional_mean_rank_ic": 0.10,
        },
        {
            "factor_id": "F-04",
            "n_valid_days": 220,
            "coverage": 0.40,
            "directional_mean_rank_ic": 0.50,
        },
    ]


def test_eligible_validation_rows_apply_day_and_coverage_thresholds():
    selected = eligible_validation_rows(rows(), min_valid_days=60, min_coverage=0.8)
    assert [item["factor_id"] for item in selected] == ["F-03", "F-02"]


def test_matched_selection_is_deterministic_on_ties():
    assert select_matched_factor_ids(rows(), 2) == ("F-02", "F-03")


def test_matched_selection_rejects_insufficient_eligible_factors():
    with pytest.raises(ValueError, match="only 2 passed"):
        select_matched_factor_ids(rows(), 3)
