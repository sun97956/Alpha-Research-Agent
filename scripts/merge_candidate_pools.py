#!/usr/bin/env python3
"""Merge per-researcher candidate reports into one auditable candidate pool."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def merge_candidate_reports(paths: list[str | Path]) -> dict[str, Any]:
    if not paths:
        raise ValueError("at least one candidate report is required")

    merged: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    formula_ids: dict[str, list[str]] = defaultdict(list)
    sources = []

    for raw_path in paths:
        path = Path(raw_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        factors = payload.get("因子") if isinstance(payload, dict) else None
        if not isinstance(factors, list):
            raise ValueError(f"candidate report must contain a 因子 list: {path}")

        sources.append(
            {
                "path": str(path.resolve()),
                "sha256": _sha256(path),
                "round_id": payload.get("实验轮次"),
                "candidate_count": len(factors),
            }
        )
        for row in factors:
            if not isinstance(row, dict):
                raise ValueError(f"invalid factor entry in candidate report: {path}")
            factor_id = row.get("种群编号")
            formula = row.get("公式")
            if not isinstance(factor_id, str) or not factor_id.strip():
                raise ValueError(f"candidate in {path} is missing 种群编号")
            if not isinstance(formula, str) or not formula.strip():
                raise ValueError(f"candidate {factor_id} in {path} is missing 公式")
            if factor_id in seen_ids:
                raise ValueError(f"duplicate candidate ID across reports: {factor_id}")
            seen_ids.add(factor_id)
            formula_ids[formula].append(factor_id)
            merged.append(row)

    merged.sort(key=lambda item: item["种群编号"])
    duplicates = {
        formula: ids for formula, ids in formula_ids.items() if len(ids) > 1
    }
    return {
        "版本": 1,
        "实验轮次": "merged-researcher-rounds",
        "来源报告": sources,
        "导出规则": (
            "合并各研究员候选报告；保留跨研究员公式重复项用于后续冗余审计；"
            "所有候选仍为待人工冻结，必须经过生命周期验证后才可进入冻结池。"
        ),
        "候选数": len(merged),
        "精确重复公式组数": len(duplicates),
        "精确重复公式": duplicates,
        "因子": merged,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Merge exported candidate reports from multiple researcher ledgers."
    )
    parser.add_argument(
        "--input",
        action="append",
        required=True,
        help="Candidate report JSON; repeat once per researcher",
    )
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    result = merge_candidate_reports(args.input)
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "candidate_count": result["候选数"],
                "exact_duplicate_formula_groups": result["精确重复公式组数"],
                "output": str(destination.resolve()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
