#!/usr/bin/env python3
"""Validate a candidate pool on 2017-2019 and update post-birth lifecycle evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from alpha_research.evaluation import append_validation_observations
from alpha_research.evaluation.context import (
    evaluate_formula_in_context,
    load_evaluation_context,
)
from alpha_research.factor.catalog import load_seed_catalog
from alpha_research.factor.lifecycle import (
    export_frozen_pool,
    lifecycle_record_path,
    load_lifecycle_record,
    save_lifecycle_record,
)

VALIDATION_PERIODS = (
    # Stop each annual signal block early enough for every 20-day label to mature
    # before the next calendar-year block begins.
    ("2017", "2017-01-01", "2017-11-29"),
    ("2018", "2018-01-01", "2018-11-29"),
    ("2019", "2019-01-01", "2019-11-29"),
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


def load_validation_pool(pool_path: Path, include_nonactive: bool = False):
    """Load ACTIVE baselines by default; include pending rows for C/D candidates."""
    return load_seed_catalog(
        pool_path,
        active_only=not include_nonactive,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate accepted candidates in three chronological 2017-2019 "
            "blocks, update their lifecycle records, and export ACTIVE factors."
        )
    )
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--candidate-pool", required=True)
    parser.add_argument(
        "--include-nonactive",
        action="store_true",
        help="Include pending candidate rows such as 待人工冻结; use for C/D pools",
    )
    parser.add_argument("--records-dir", required=True)
    parser.add_argument("--output-records-dir", required=True)
    parser.add_argument("--output-pool", required=True)
    parser.add_argument("--output-report", default="results/factor_validation_report.json")
    parser.add_argument("--load-end", default="2019-12-31")
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--min-cross-section", type=int, default=30)
    parser.add_argument("--hac-lags", type=int, default=20)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.horizon != 20:
        raise ValueError("the frozen 2017-2019 lifecycle protocol requires a 20-day label")
    if date.fromisoformat(args.load_end) < date(2019, 12, 31):
        raise ValueError("--load-end must include 2019-12-31 so 2019 labels can mature")

    data_dir = Path(args.data_dir).resolve()
    pool_path = Path(args.candidate_pool).resolve()
    records_dir = Path(args.records_dir).resolve()
    output_records_dir = Path(args.output_records_dir).resolve()
    output_pool = Path(args.output_pool).resolve()
    report_path = Path(args.output_report).resolve()
    if output_records_dir == records_dir or records_dir in output_records_dir.parents:
        raise ValueError(
            "output-records-dir must be separate from and outside records-dir"
        )

    factors = load_validation_pool(pool_path, include_nonactive=args.include_nonactive)
    if not factors:
        pool_kind = "candidate pool" if args.include_nonactive else "active factor pool"
        raise ValueError(f"{pool_kind} contains no factors")
    context = load_evaluation_context(
        data_dir=data_dir,
        load_end=args.load_end,
        horizon=args.horizon,
        allow_static_sector=False,
    )

    output_records_dir.mkdir(parents=True, exist_ok=True)
    updated_records = []
    factor_reports: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []

    for factor in factors:
        record_path = lifecycle_record_path(records_dir, factor.factor_id)
        if not record_path.is_file():
            failures.append({
                "factor_id": factor.factor_id,
                "error": f"lifecycle record not found: {record_path}",
            })
            continue

        try:
            record = load_lifecycle_record(record_path)
            if record.formula != factor.formula:
                raise ValueError("candidate formula does not match lifecycle formula")
            if (
                factor.expected_direction is not None
                and factor.expected_direction != record.expected_direction
            ):
                raise ValueError(
                    "candidate expected_direction does not match lifecycle record"
                )

            period_summaries = []
            period_reports = []
            for period_id, start, end in VALIDATION_PERIODS:
                summary = evaluate_formula_in_context(
                    formula=record.formula,
                    context=context,
                    start_date=start,
                    end_date=end,
                    expected_direction=record.expected_direction,
                    min_cross_section=args.min_cross_section,
                    hac_lags=args.hac_lags,
                    allow_static_sector=False,
                )
                period_summaries.append((period_id, start, end, summary))
                period_reports.append({
                    "period_id": period_id,
                    "requested_start": start,
                    "requested_end": end,
                    "metrics": summary.to_dict(),
                })

            updated, skipped_periods = append_validation_observations(
                record,
                period_summaries,
            )
            destination = output_records_dir / record_path.name
            save_lifecycle_record(updated, destination)
            updated_records.append(updated)
            factor_reports.append({
                "factor_id": factor.factor_id,
                "formula": factor.formula,
                "previous_status": record.status,
                "new_status": updated.status,
                "observation_count": len(updated.observations),
                "skipped_periods": list(skipped_periods),
                "periods": period_reports,
                "output_record": str(destination),
            })
        except Exception as exc:
            failures.append({
                "factor_id": factor.factor_id,
                "error": f"{type(exc).__name__}: {exc}",
            })

    report: dict[str, Any] = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "status": "failed" if failures else "completed",
        "data_dir": str(data_dir),
        "load_end": args.load_end,
        "candidate_pool": str(pool_path),
        "candidate_pool_sha256": _sha256(pool_path),
        "include_nonactive": args.include_nonactive,
        "records_dir": str(records_dir),
        "output_records_dir": str(output_records_dir),
        "validation_periods": [
            {"period_id": period, "start": start, "end": end}
            for period, start, end in VALIDATION_PERIODS
        ],
        "candidate_count": len(factors),
        "validated_count": len(factor_reports),
        "active_count": sum(item.status == "ACTIVE" for item in updated_records),
        "factor_results": factor_reports,
        "failures": failures,
    }

    if not failures:
        frozen_path = export_frozen_pool(updated_records, output_pool)
        report["frozen_pool"] = str(frozen_path)
        report["frozen_pool_sha256"] = _sha256(frozen_path)
    elif output_pool.exists():
        output_pool.unlink()

    _write_json(report_path, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
