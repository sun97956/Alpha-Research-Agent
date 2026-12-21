"""Check Experiment B inputs and local Python environment before an expensive run."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import yaml

from alpha_research.factor.validation import FormulaConstraints, validate_formula


REQUIRED_SCHEMAS = {
    "panel.parquet": {"date", "permno", "open", "high", "low", "close", "volume", "mktcap"},
    "securities.parquet": {"permno", "ticker", "sector_name"},
    "membership_intervals.parquet": {"permno", "start_date", "end_date"},
    "spy_benchmark.parquet": {"date", "vwretd"},
    "precomp_fields.parquet": {"date", "permno", "ivol20", "resid_ret"},
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/experiment_b.yaml")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--seed-pool", default=None)
    args = parser.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    data_dir = Path(args.data_dir or cfg["data"]["directory"])
    seed_path = Path(args.seed_pool or cfg["data"]["seed_pool"])
    errors: list[str] = []

    print(f"Python: {sys.version.split()[0]}")
    if sys.version_info[:2] != (3, 11):
        errors.append("Project requires Python 3.11.x exactly.")

    for filename, required in REQUIRED_SCHEMAS.items():
        path = data_dir / filename
        if not path.is_file():
            errors.append(f"Missing data file: {path}")
            continue
        parquet = pq.ParquetFile(path)
        columns = set(parquet.schema_arrow.names)
        missing = sorted(required - columns)
        if missing:
            errors.append(f"{filename} missing columns: {missing}")
        print(f"{filename}: {parquet.metadata.num_rows:,} rows; schema OK={not missing}")

    if seed_path.is_file():
        payload = json.loads(seed_path.read_text(encoding="utf-8"))
        seeds = payload.get("因子", [])
        if len(seeds) != 50:
            errors.append(f"Expected 50 seed factors, found {len(seeds)}")
        seed_limits = FormulaConstraints(
            max_operators=cfg["evolution"]["max_operators"],
            max_rolling_window=cfg["evolution"]["seed_max_rolling_window"],
        )
        rejected = []
        for item in seeds:
            formula = item.get("公式", "")
            result = validate_formula(formula, seed_limits, allow_static_sector=False)
            if not result.accepted:
                rejected.append((item.get("种群编号"), result.reasons))
        if rejected:
            errors.append(f"Invalid seed formulas: {rejected[:5]}")
        print(f"Seed pool: {len(seeds)} formulas; all valid={not rejected}")
    else:
        errors.append(f"Missing seed pool: {seed_path}")

    try:
        import lightgbm  # noqa: F401
        import scipy  # noqa: F401
        import sklearn  # noqa: F401
        import yaml as yaml_check  # noqa: F401
        print("Core dependencies: OK")
    except ImportError as exc:
        errors.append(f"Missing Python dependency: {exc}")

    if errors:
        print("\nPREFLIGHT FAILED")
        for error in errors:
            print(f"- {error}")
        return 1

    print("\nPREFLIGHT PASSED. Inputs and dependencies are ready.")
    print("Run: .\\run_experiment_b.ps1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
