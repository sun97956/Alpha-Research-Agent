from __future__ import annotations

import json

import pandas as pd
import pytest

from scripts.preflight_smoke_test import validate_inputs


def _write_minimal_data(data_dir):
    data_dir.mkdir()
    pd.DataFrame(
        {
            "date": pd.to_datetime(["2016-01-04"]),
            "permno": [10001],
            "open": [10.0],
            "high": [11.0],
            "low": [9.0],
            "close": [10.5],
            "volume": [1000.0],
            "mktcap": [1_000_000.0],
        }
    ).to_parquet(data_dir / "panel.parquet", index=False)
    pd.DataFrame({"permno": [10001], "sector_name": ["Technology"]}).to_parquet(
        data_dir / "securities.parquet", index=False
    )
    pd.DataFrame(
        {
            "permno": [10001],
            "start_date": pd.to_datetime(["2010-01-01"]),
            "end_date": pd.to_datetime(["2020-01-01"]),
        }
    ).to_parquet(data_dir / "membership_intervals.parquet", index=False)
    pd.DataFrame(
        {"date": pd.to_datetime(["2016-01-04"]), "vwretd": [0.001]}
    ).to_parquet(data_dir / "spy_benchmark.parquet", index=False)


def test_preflight_accepts_required_parquet_schemas_and_active_seed_pool(tmp_path):
    data_dir = tmp_path / "data"
    _write_minimal_data(data_dir)
    seed_pool = tmp_path / "population.json"
    seed_pool.write_text(
        json.dumps(
            {
                "factors": [
                    {
                        "id": "seed-1",
                        "formula": "rank(close)",
                        "status": "ACTIVE",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    report = validate_inputs(data_dir, seed_pool)

    assert report["active_seed_factor_count"] == 1
    assert set(report["tables"]) == {
        "panel.parquet",
        "securities.parquet",
        "membership_intervals.parquet",
        "spy_benchmark.parquet",
    }
    assert report["tables"]["panel.parquet"]["rows"] == 1


def test_preflight_fails_when_required_data_table_is_missing(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    seed_pool = tmp_path / "population.json"
    seed_pool.write_text('{"factors": []}', encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="panel.parquet"):
        validate_inputs(data_dir, seed_pool)


def test_preflight_fails_when_required_panel_column_is_missing(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    pd.DataFrame({"date": pd.to_datetime(["2016-01-04"])}).to_parquet(
        data_dir / "panel.parquet", index=False
    )
    seed_pool = tmp_path / "population.json"
    seed_pool.write_text('{"factors": []}', encoding="utf-8")

    with pytest.raises(ValueError, match="missing columns"):
        validate_inputs(data_dir, seed_pool)
