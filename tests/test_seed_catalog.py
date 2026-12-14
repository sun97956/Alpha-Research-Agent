import json

import pytest

from alpha_research.factor.catalog import SeedFactor, load_seed_catalog


def test_load_seed_catalog_keeps_active_pool_entries(tmp_path):
    path = tmp_path / "population.json"
    path.write_text(
        json.dumps(
            {
                "因子": [
                    {
                        "种群编号": "G0-01",
                        "状态": "在池",
                        "公式": "rank(close)",
                        "家族": "反转",
                        "经济意义": "Short-term reversal.",
                        "预期符号": 1,
                    },
                    {
                        "种群编号": "G0-02",
                        "状态": "淘汰",
                        "公式": "rank(volume)",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    factors = load_seed_catalog(path)
    assert factors == (
        SeedFactor(
            factor_id="G0-01",
            formula="rank(close)",
            family="反转",
            economic_meaning="Short-term reversal.",
            expected_direction=1,
        ),
    )


def test_load_seed_catalog_rejects_duplicate_ids(tmp_path):
    path = tmp_path / "population.json"
    path.write_text(
        json.dumps(
            [
                {"id": "F-01", "formula": "rank(close)"},
                {"id": "F-01", "formula": "rank(volume)"},
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate seed factor ID"):
        load_seed_catalog(path)


def test_load_seed_catalog_rejects_invalid_direction(tmp_path):
    path = tmp_path / "population.json"
    path.write_text(
        json.dumps([{"id": "F-01", "formula": "rank(close)", "expected_direction": 0}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid expected direction"):
        load_seed_catalog(path)
