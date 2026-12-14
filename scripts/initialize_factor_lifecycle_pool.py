#!/usr/bin/env python3
"""Initialize lifecycle records for a frozen factor-pool experiment cohort."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from alpha_research.factor.catalog import load_seed_catalog
from alpha_research.factor.lifecycle import (
    FactorLifecycleRecord,
    lifecycle_record_path,
    save_lifecycle_record,
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    temporary.replace(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create PROVISIONAL lifecycle records before the common 2017-2019 "
            "validation window. Use --include-nonactive for exported C/D candidates."
        )
    )
    parser.add_argument("--candidate-pool", required=True)
    parser.add_argument("--records-dir", required=True)
    parser.add_argument("--birth-period-end", default="2015-12-31")
    parser.add_argument(
        "--born-at",
        default=None,
        help="Actual initialization timestamp; defaults to the current UTC time",
    )
    parser.add_argument(
        "--include-nonactive",
        action="store_true",
        help="Include candidate rows such as 待人工冻结; use for C/D exported candidates",
    )
    parser.add_argument("--report", default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    date.fromisoformat(args.birth_period_end)
    born_at = args.born_at or datetime.now(UTC).isoformat()
    datetime.fromisoformat(born_at)

    pool_path = Path(args.candidate_pool).resolve()
    records_dir = Path(args.records_dir).resolve()
    if not pool_path.is_file():
        raise FileNotFoundError(pool_path)

    factors = load_seed_catalog(
        pool_path,
        active_only=not args.include_nonactive,
    )
    if not factors:
        pool_kind = "candidate pool" if args.include_nonactive else "active baseline pool"
        raise ValueError(f"{pool_kind} contains no factors")

    destinations = [
        lifecycle_record_path(records_dir, factor.factor_id)
        for factor in factors
    ]
    existing = [path for path in destinations if path.exists()]
    if existing:
        raise FileExistsError(
            "refusing to overwrite existing lifecycle records: "
            + ", ".join(str(path) for path in existing[:5])
        )

    for factor in factors:
        record = FactorLifecycleRecord(
            factor_id=factor.factor_id,
            formula=factor.formula,
            born_at=born_at,
            birth_period_end=args.birth_period_end,
            expected_direction=factor.expected_direction or 1,
        )
        save_lifecycle_record(
            record,
            lifecycle_record_path(records_dir, factor.factor_id),
        )

    report_path = (
        Path(args.report).resolve()
        if args.report
        else records_dir / "initialization_report.json"
    )
    report: dict[str, Any] = {
        "schema_version": 1,
        "status": "completed",
        "created_at": datetime.now(UTC).isoformat(),
        "candidate_pool": str(pool_path),
        "candidate_pool_sha256": _sha256(pool_path),
        "records_dir": str(records_dir),
        "birth_period_end": args.birth_period_end,
        "born_at": born_at,
        "include_nonactive": args.include_nonactive,
        "cohort_freeze_semantics": (
            "birth_period_end is the common information cutoff for the cohort; "
            "born_at records when this lifecycle record was actually initialized"
        ),
        "factor_count": len(factors),
        "factor_ids": [factor.factor_id for factor in factors],
    }
    _write_json(report_path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
