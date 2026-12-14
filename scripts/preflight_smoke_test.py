#!/usr/bin/env python3
"""Validate local data, seed pool, and runtime prerequisites before a smoke run."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from alpha_research.factor.catalog import load_seed_catalog

REQUIRED_PARQUET_COLUMNS = {
    "panel.parquet": {
        "date", "permno", "open", "high", "low", "close", "volume",
        "mktcap",
    },
    "securities.parquet": {"permno", "sector_name"},
    "membership_intervals.parquet": {"permno", "start_date", "end_date"},
    "spy_benchmark.parquet": {"date", "vwretd"},
}
OPTIONAL_PARQUET_COLUMNS = {
    "precomp_fields.parquet": {"date", "permno", "ivol20", "resid_ret"},
}


def inspect_parquet(path: Path, required_columns: set[str]) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"required data file not found: {path}")
    parquet = pq.ParquetFile(path)
    columns = set(parquet.schema_arrow.names)
    missing = sorted(required_columns - columns)
    if missing:
        raise ValueError(f"{path.name} is missing columns: {missing}")
    return {
        "path": str(path.resolve()),
        "size_bytes": path.stat().st_size,
        "rows": parquet.metadata.num_rows,
        "row_groups": parquet.metadata.num_row_groups,
        "columns": sorted(columns),
    }


def validate_inputs(data_dir: Path, seed_pool: Path) -> dict[str, Any]:
    if not data_dir.is_dir():
        raise FileNotFoundError(f"data directory not found: {data_dir}")
    tables: dict[str, Any] = {}
    for filename, columns in REQUIRED_PARQUET_COLUMNS.items():
        tables[filename] = inspect_parquet(data_dir / filename, columns)

    optional = data_dir / "precomp_fields.parquet"
    if optional.exists():
        tables[optional.name] = inspect_parquet(
            optional, OPTIONAL_PARQUET_COLUMNS[optional.name]
        )

    if not seed_pool.is_file():
        raise FileNotFoundError(f"seed pool not found: {seed_pool}")
    seeds = load_seed_catalog(seed_pool, active_only=True)
    if not seeds:
        raise ValueError("seed pool contains no active factors")

    return {
        "data_dir": str(data_dir.resolve()),
        "seed_pool": str(seed_pool.resolve()),
        "active_seed_factor_count": len(seeds),
        "tables": tables,
        "total_data_bytes": sum(item["size_bytes"] for item in tables.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check local prerequisites for a bounded multi-agent smoke run."
    )
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--seed-pool", required=True)
    parser.add_argument("--opencode-bin", default="opencode")
    parser.add_argument(
        "--require-opencode",
        action="store_true",
        help="Fail if the OpenCode executable is not available on PATH.",
    )
    args = parser.parse_args()

    report = validate_inputs(Path(args.data_dir), Path(args.seed_pool))
    executable = shutil.which(args.opencode_bin)
    report["opencode_executable"] = executable
    report["opencode_available"] = executable is not None
    if args.require_opencode and executable is None:
        raise FileNotFoundError(
            f"OpenCode executable {args.opencode_bin!r} was not found on PATH"
        )

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if executable is None:
        print(
            "DATA PREFLIGHT PASSED; OpenCode is not installed or not on PATH. "
            "Install/authenticate it before the model-backed run."
        )
    else:
        print("PREFLIGHT PASSED. Check provider authentication with opencode auth list.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
