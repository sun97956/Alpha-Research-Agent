#!/usr/bin/env python3
"""Preflight checks for a local Alpha Research Agent experiment."""
from __future__ import annotations

import argparse
import importlib.metadata
import shutil
import subprocess
import sys
from pathlib import Path

from alpha_research.factor.catalog import load_seed_catalog


REQUIRED_PACKAGES = (
    "numpy",
    "pandas",
    "pyarrow",
    "scipy",
    "lightgbm",
    "scikit-learn",
    "PyYAML",
)
REQUIRED_DATA_FILES = (
    "panel.parquet",
    "securities.parquet",
    "membership_intervals.parquet",
    "spy_benchmark.parquet",
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check local Python, data, seed pool, and OpenCode readiness."
    )
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--seed-pool", required=True)
    parser.add_argument("--opencode-bin", default="opencode")
    args = parser.parse_args()

    failures: list[str] = []
    print(f"Python: {sys.version.split()[0]}")

    agent_profile = Path(".opencode/agents/single-researcher.md")
    if not agent_profile.is_file():
        failures.append(f"Missing C experiment agent profile: {agent_profile.resolve()}")
    else:
        print(f"[OK] Single-agent profile: {agent_profile.resolve()}")
    if sys.version_info[:2] != (3, 11):
        failures.append("Project requires Python 3.11.x.")

    for package in REQUIRED_PACKAGES:
        try:
            version = importlib.metadata.version(package)
            print(f"[OK] {package}=={version}")
        except importlib.metadata.PackageNotFoundError:
            failures.append(f"Missing Python package: {package}")

    try:
        import pyarrow.parquet as pq
    except ImportError:
        pq = None
        failures.append("Missing Python package: pyarrow")

    data_dir = Path(args.data_dir).expanduser()
    for filename in REQUIRED_DATA_FILES:
        path = data_dir / filename
        if not path.is_file():
            failures.append(f"Missing data file: {path}")
            continue
        if pq is None:
            continue
        try:
            metadata = pq.read_metadata(path)
            print(
                f"[OK] {path} ({metadata.num_rows:,} rows, "
                f"{metadata.num_row_groups} row groups)"
            )
        except Exception as exc:
            failures.append(f"Cannot read Parquet metadata for {path}: {exc}")

    seed_path = Path(args.seed_pool).expanduser()
    if not seed_path.is_file():
        failures.append(f"Missing seed pool: {seed_path}")
    else:
        try:
            factors = load_seed_catalog(seed_path, active_only=True)
            if not factors:
                failures.append("Seed pool has no active factors.")
            else:
                print(f"[OK] Active seed factors: {len(factors)}")
        except Exception as exc:
            failures.append(f"Invalid seed pool {seed_path}: {exc}")

    executable = shutil.which(args.opencode_bin)
    if executable is None:
        failures.append(
            f"OpenCode executable not found: {args.opencode_bin}. "
            "Install OpenCode and complete authentication."
        )
    else:
        print(f"[OK] OpenCode executable: {executable}")
        try:
            result = subprocess.run(
                [executable, "auth", "list"],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            if result.returncode != 0:
                failures.append(
                    "OpenCode auth check failed. Run 'opencode auth list' "
                    "and complete provider authentication."
                )
            else:
                print("[OK] OpenCode auth command completed")
        except (OSError, subprocess.TimeoutExpired) as exc:
            failures.append(f"Could not check OpenCode authentication: {exc}")

    if failures:
        print("\nPREFLIGHT FAILED")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("\nPREFLIGHT PASSED")
    print("This check does not run a research round or make model calls.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
