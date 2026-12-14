#!/usr/bin/env python3
"""Run matched A/B/C/D frozen-pool comparisons under one LightGBM protocol."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alpha_research.evaluation.comparison import (
    eligible_validation_rows,
    select_matched_factor_ids,
)
from alpha_research.evaluation.context import (
    evaluate_formula_in_context,
    load_evaluation_context,
)
from alpha_research.evaluation.lightgbm import (
    LightGBMConfig,
    run_lightgbm_evaluation,
    save_lightgbm_result,
)
from alpha_research.factor.catalog import SeedFactor, load_seed_catalog

REQUIRED_DATA_FILES = (
    "panel.parquet",
    "securities.parquet",
    "membership_intervals.parquet",
    "spy_benchmark.parquet",
)
GROUP_NAMES = {
    "A": "Seed factor baseline",
    "B": "Traditional search (Alpha-Mining-Harness)",
    "C": "Single-agent research",
    "D": "Multi-agent research",
}
SUMMARY_FIELDS = (
    "group",
    "group_name",
    "mode",
    "status",
    "skip_reason",
    "feature_count",
    "best_iteration",
    "test_rows",
    "mean_rank_ic",
    "icir",
    "hac_tstat",
    "positive_ic_day_rate",
    "coverage",
    "metrics_path",
    "predictions_path",
    "reused_full_result",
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


def _git_commit(project_root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    value = result.stdout.strip()
    return value if result.returncode == 0 and value else None


def _load_groups(args: argparse.Namespace) -> dict[str, tuple[SeedFactor, ...]]:
    paths = {
        "A": Path(args.pool_a).resolve(),
        "B": Path(args.pool_b).resolve(),
        "C": Path(args.pool_c).resolve(),
        "D": Path(args.pool_d).resolve(),
    }
    groups: dict[str, tuple[SeedFactor, ...]] = {}
    for group, path in paths.items():
        if not path.is_file():
            raise FileNotFoundError(f"group {group} pool not found: {path}")
        factors = load_seed_catalog(path, active_only=True)
        if not factors and group in ("A", "B"):
            raise ValueError(
                f"baseline group {group} has no active factors in {path}; "
                "the A and B reference pools must be non-empty"
            )
        groups[group] = factors
    return groups


def _validation_rows(
    factors: tuple[SeedFactor, ...],
    context: Any,
    start: str,
    end: str,
    min_cross_section: int,
    hac_lags: int,
) -> list[dict[str, Any]]:
    rows = []
    for factor in factors:
        direction = factor.expected_direction or 1
        summary = evaluate_formula_in_context(
            formula=factor.formula,
            context=context,
            start_date=start,
            end_date=end,
            expected_direction=direction,
            min_cross_section=min_cross_section,
            hac_lags=hac_lags,
            allow_static_sector=False,
        )
        row = {
            "factor_id": factor.factor_id,
            "formula": factor.formula,
            "expected_direction": direction,
            **summary.to_dict(),
        }
        rows.append(row)
    return rows


def _result_row(
    group: str,
    mode: str,
    feature_count: int,
    result: Any,
    metrics_path: Path,
    predictions_path: Path,
    reused_full_result: bool = False,
) -> dict[str, Any]:
    metrics = result.test_metrics
    return {
        "group": group,
        "group_name": GROUP_NAMES[group],
        "mode": mode,
        "status": "completed",
        "skip_reason": None,
        "feature_count": feature_count,
        "best_iteration": result.best_iteration,
        "test_rows": result.test_rows,
        "mean_rank_ic": metrics.get("mean_rank_ic"),
        "icir": metrics.get("icir"),
        "hac_tstat": metrics.get("hac_tstat"),
        "positive_ic_day_rate": metrics.get("positive_ic_day_rate"),
        "coverage": metrics.get("coverage"),
        "metrics_path": str(metrics_path),
        "predictions_path": str(predictions_path),
        "reused_full_result": reused_full_result,
    }


def _skipped_result_row(
    group: str,
    mode: str,
    feature_count: int,
    reason: str,
) -> dict[str, Any]:
    return {
        "group": group,
        "group_name": GROUP_NAMES[group],
        "mode": mode,
        "status": "skipped",
        "skip_reason": reason,
        "feature_count": feature_count,
        "best_iteration": None,
        "test_rows": 0,
        "mean_rank_ic": None,
        "icir": None,
        "hac_tstat": None,
        "positive_ic_day_rate": None,
        "coverage": None,
        "metrics_path": None,
        "predictions_path": None,
        "reused_full_result": False,
    }


def _write_summary(output_dir: Path, rows: list[dict[str, Any]]) -> None:
    _write_json(output_dir / "comparison_summary.json", {"runs": rows})
    with (output_dir / "comparison_summary.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compare four frozen factor pools on identical data, labels, time "
            "splits, and LightGBM settings."
        )
    )
    parser.add_argument("--data-dir", required=True)
    parser.add_argument(
        "--pool-a",
        required=True,
        help="ACTIVE factor pool frozen after common 2017-2019 validation",
    )
    parser.add_argument(
        "--pool-b",
        required=True,
        help="ACTIVE V1 traditional-search pool, snapshotted before its window-3 validation",
    )
    parser.add_argument(
        "--pool-c",
        required=True,
        help="ACTIVE single-agent pool exported after common 2017-2019 validation",
    )
    parser.add_argument(
        "--pool-d",
        required=True,
        help="ACTIVE multi-agent pool exported after common 2017-2019 validation",
    )
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--output-root", default="results/abcd")
    parser.add_argument("--load-end", default="2026-09-30")
    parser.add_argument("--validation-start", default="2017-01-01")
    parser.add_argument("--validation-end", default="2019-11-29")
    parser.add_argument("--matched-factor-count", type=int, default=None)
    parser.add_argument(
        "--evaluation-mode",
        choices=("full", "matched", "both"),
        default="both",
    )
    parser.add_argument("--test-start", default="2020-01-02")
    parser.add_argument("--test-end", default="2026-08-31")
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--min-cross-section", type=int, default=30)
    parser.add_argument("--hac-lags", type=int, default=20)
    parser.add_argument("--n-estimators", type=int, default=800)
    parser.add_argument("--learning-rate", type=float, default=0.03)
    parser.add_argument("--num-leaves", type=int, default=31)
    parser.add_argument("--min-child-samples", type=int, default=100)
    parser.add_argument("--early-stopping-rounds", type=int, default=50)
    parser.add_argument("--purge-trading-days", type=int, default=21)
    parser.add_argument("--random-state", type=int, default=42)
    parser.add_argument("--n-jobs", type=int, default=-1)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.experiment_id):
        raise ValueError("--experiment-id may contain only letters, numbers, '.', '_' and '-'")
    if args.validation_end >= args.test_start:
        raise ValueError("validation period must end before the final test period starts")
    if args.horizon != 20:
        raise ValueError("the frozen A/B/C/D protocol currently requires a 20-day label")

    project_root = Path.cwd().resolve()
    data_dir = Path(args.data_dir).resolve()
    groups = _load_groups(args)
    for name in REQUIRED_DATA_FILES:
        if not (data_dir / name).is_file():
            raise FileNotFoundError(f"required data file not found: {data_dir / name}")

    config = LightGBMConfig(
        test_start=args.test_start,
        test_end=args.test_end,
        label_horizon=args.horizon,
        min_cross_section=args.min_cross_section,
        hac_lags=args.hac_lags,
        n_estimators=args.n_estimators,
        learning_rate=args.learning_rate,
        num_leaves=args.num_leaves,
        min_child_samples=args.min_child_samples,
        early_stopping_rounds=args.early_stopping_rounds,
        random_state=args.random_state,
        n_jobs=args.n_jobs,
        purge_trading_days=args.purge_trading_days,
    )

    output_dir = Path(args.output_root).resolve() / args.experiment_id
    if output_dir.exists():
        raise FileExistsError(
            f"experiment output already exists: {output_dir}; use a new --experiment-id"
        )
    output_dir.mkdir(parents=True)

    pool_paths = {
        "A": Path(args.pool_a).resolve(),
        "B": Path(args.pool_b).resolve(),
        "C": Path(args.pool_c).resolve(),
        "D": Path(args.pool_d).resolve(),
    }
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "experiment_id": args.experiment_id,
        "status": "running",
        "created_at": datetime.now(UTC).isoformat(),
        "code_commit_sha": _git_commit(project_root),
        "data_dir": str(data_dir),
        "data_files": {
            name: {
                "path": str(data_dir / name),
                "size_bytes": (data_dir / name).stat().st_size,
                "sha256": _sha256(data_dir / name),
            }
            for name in REQUIRED_DATA_FILES
        },
        "groups": {
            group: {
                "name": GROUP_NAMES[group],
                "pool_path": str(pool_paths[group]),
                "pool_sha256": _sha256(pool_paths[group]),
                "factor_count": len(groups[group]),
                "availability": (
                    "available" if groups[group] else "no_active_factors"
                ),
            }
            for group in ("A", "B", "C", "D")
        },
        "validation": {
            "start": args.validation_start,
            "end": args.validation_end,
            "selection_metric": "directional_mean_rank_ic",
            "min_valid_days": 60,
            "min_coverage": 0.80,
            "selection_rule": (
                "For matched comparison, rank factors only on the 2017-2019 "
                "validation period; ties are broken by factor_id."
            ),
        },
        "lightgbm_config": config.__dict__,
        "evaluation_mode": args.evaluation_mode,
        "completed_model_runs": [],
    }
    manifest_path = output_dir / "experiment_manifest.json"
    _write_json(manifest_path, manifest)
    completed_rows: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []

    try:
        context = load_evaluation_context(
            data_dir=data_dir,
            load_end=args.load_end,
            horizon=args.horizon,
            allow_static_sector=False,
        )

        validation_by_group: dict[str, list[dict[str, Any]]] = {}
        eligible_counts: dict[str, int] = {}
        formulas_by_group: dict[str, dict[str, str]] = {}
        for group in ("A", "B", "C", "D"):
            factors = groups[group]
            formulas_by_group[group] = {
                factor.factor_id: factor.formula for factor in factors
            }
            validation_rows = (
                _validation_rows(
                    factors=factors,
                    context=context,
                    start=args.validation_start,
                    end=args.validation_end,
                    min_cross_section=args.min_cross_section,
                    hac_lags=args.hac_lags,
                )
                if factors
                else []
            )
            validation_by_group[group] = validation_rows
            eligible_counts[group] = len(
                eligible_validation_rows(validation_rows)
            )
            _write_json(
                output_dir / f"validation_metrics_{group}.json",
                {
                    "group": group,
                    "group_name": GROUP_NAMES[group],
                    "validation_start": args.validation_start,
                    "validation_end": args.validation_end,
                    "factor_count": len(factors),
                    "validation_status": (
                        "completed" if factors else "skipped_no_active_factors"
                    ),
                    "eligible_factor_count": eligible_counts[group],
                    "factors": validation_rows,
                },
            )
            manifest["last_completed_stage"] = f"validation_{group}"
            _write_json(manifest_path, manifest)

        matched_requested = args.evaluation_mode in ("matched", "both")
        requested_count = (
            args.matched_factor_count
            if args.matched_factor_count is not None
            else min(eligible_counts.values())
        )
        matched_skip_reason = None
        if not matched_requested:
            matched_skip_reason = "matched_comparison_not_requested"
        elif requested_count < 1:
            matched_skip_reason = (
                "no common matched factor count: at least one group has no "
                "eligible active factors in the validation period"
            )
        elif any(count < requested_count for count in eligible_counts.values()):
            matched_skip_reason = (
                f"requested {requested_count} matched factors but eligible counts "
                f"are {eligible_counts}"
            )

        matched_count = 0 if matched_skip_reason else requested_count
        matched_ids: dict[str, tuple[str, ...]] = {}
        matched_formulas: dict[str, dict[str, str]] = {}
        if matched_count:
            matched_ids = {
                group: select_matched_factor_ids(
                    validation_by_group[group],
                    matched_count,
                )
                for group in ("A", "B", "C", "D")
            }
            matched_formulas = {
                group: {
                    factor_id: formulas_by_group[group][factor_id]
                    for factor_id in matched_ids[group]
                }
                for group in ("A", "B", "C", "D")
            }

        _write_json(
            output_dir / "matched_factor_selection.json",
            {
                "matched_factor_count": matched_count,
                "matched_comparison_status": (
                    "available" if matched_count else "skipped"
                ),
                "skip_reason": matched_skip_reason,
                "eligible_factor_counts": eligible_counts,
                "selection_period": [args.validation_start, args.validation_end],
                "selection_metric": "directional_mean_rank_ic",
                "selection": {
                    group: list(matched_ids.get(group, ()))
                    for group in ("A", "B", "C", "D")
                },
            },
        )
        manifest["matched_factor_count"] = matched_count
        manifest["matched_factor_ids"] = {
            group: list(matched_ids.get(group, ()))
            for group in ("A", "B", "C", "D")
        }
        manifest["matched_comparison_status"] = (
            "available" if matched_count else "skipped"
        )
        manifest["matched_comparison_skip_reason"] = matched_skip_reason
        _write_json(manifest_path, manifest)

        for group in ("A", "B", "C", "D"):
            modes: list[tuple[str, dict[str, str]]] = []
            if args.evaluation_mode in ("full", "both"):
                modes.append(("full", formulas_by_group[group]))
            if args.evaluation_mode in ("matched", "both"):
                modes.append(("matched", matched_formulas.get(group, {})))

            for mode, formulas in modes:
                if not formulas:
                    reason = (
                        matched_skip_reason
                        if mode == "matched" and matched_skip_reason
                        else "group_has_no_active_factors"
                    )
                    row = _skipped_result_row(
                        group=group,
                        mode=mode,
                        feature_count=0,
                        reason=reason,
                    )
                    summary_rows.append(row)
                    manifest["skipped_model_runs"] = [
                        item for item in summary_rows if item["status"] == "skipped"
                    ]
                    _write_summary(output_dir, summary_rows)
                    _write_json(manifest_path, manifest)
                    continue

                result, predictions = run_lightgbm_evaluation(
                    context=context,
                    factor_formulas=formulas,
                    config=config,
                )
                metrics_path, predictions_path = save_lightgbm_result(
                    result=result,
                    predictions=predictions,
                    output_json=output_dir / f"{group}_{mode}_metrics.json",
                    output_predictions=output_dir / f"{group}_{mode}_predictions.parquet",
                )
                row = _result_row(
                    group=group,
                    mode=mode,
                    feature_count=len(formulas),
                    result=result,
                    metrics_path=metrics_path,
                    predictions_path=predictions_path,
                )
                completed_rows.append(row)
                summary_rows.append(row)
                manifest["completed_model_runs"] = completed_rows
                manifest["last_completed_stage"] = f"model_{group}_{mode}"
                _write_summary(output_dir, summary_rows)
                _write_json(manifest_path, manifest)

        has_skips = any(item["status"] == "skipped" for item in summary_rows)
        manifest["status"] = "completed_with_skips" if has_skips else "completed"
        manifest["finished_at"] = datetime.now(UTC).isoformat()
        manifest["completed_model_runs"] = completed_rows
        manifest["skipped_model_runs"] = [
            item for item in summary_rows if item["status"] == "skipped"
        ]
        _write_summary(output_dir, summary_rows)
        _write_json(manifest_path, manifest)
        print(
            json.dumps(
                {
                    "status": manifest["status"],
                    "experiment_dir": str(output_dir),
                    "matched_factor_count": matched_count,
                    "completed_model_runs": completed_rows,
                    "skipped_model_runs": manifest["skipped_model_runs"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except Exception as exc:
        manifest["status"] = "failed"
        manifest["finished_at"] = datetime.now(UTC).isoformat()
        manifest["error_type"] = type(exc).__name__
        manifest["error_message"] = str(exc)
        manifest["completed_model_runs"] = completed_rows
        manifest["skipped_model_runs"] = [
            item for item in summary_rows if item["status"] == "skipped"
        ]
        _write_summary(output_dir, summary_rows)
        _write_json(manifest_path, manifest)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
