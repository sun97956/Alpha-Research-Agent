"""Export evaluated research candidates for manual factor-pool freezing.

This exporter does not decide that an evaluated factor is ACTIVE. It preserves
candidate lineage and metrics, and marks every exported row as pending a
separate, explicit human pool-freeze decision.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def _read_events(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"invalid JSONL in {path} at line {line_number}"
                ) from exc
            if not isinstance(event, dict) or not isinstance(event.get("event_type"), str):
                raise ValueError(
                    f"invalid event structure in {path} at line {line_number}"
                )
            events.append(event)
    if not events:
        raise ValueError(f"ledger is empty: {path}")
    return events


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_candidate_pool_report(ledger_path: str | Path) -> dict[str, Any]:
    """Collect accepted, numerically evaluated candidates from a round ledger."""
    path = Path(ledger_path)
    events = _read_events(path)
    round_ids = {
        event.get("round_id")
        for event in events
        if isinstance(event.get("round_id"), str)
    }
    if len(round_ids) != 1:
        raise ValueError("ledger must contain exactly one round_id")
    round_id = next(iter(round_ids))

    hypotheses: dict[str, dict[str, Any]] = {}
    candidates: dict[str, dict[str, Any]] = {}
    decisions: dict[str, dict[str, Any]] = {}
    metrics: dict[str, list[dict[str, Any]]] = {}

    for event in events:
        event_type = event["event_type"]
        payload = event.get("payload", {})
        if not isinstance(payload, dict):
            continue
        if event_type == "hypothesis_registered":
            hypothesis_id = payload.get("hypothesis_id")
            if isinstance(hypothesis_id, str):
                hypotheses[hypothesis_id] = payload
        elif event_type == "candidate_registered":
            candidate_id = payload.get("candidate_id")
            if isinstance(candidate_id, str):
                candidates[candidate_id] = payload
        elif event_type == "review_decision":
            decision_payload = payload.get("decision", payload)
            if isinstance(decision_payload, dict):
                candidate_id = decision_payload.get("candidate_id")
                if isinstance(candidate_id, str):
                    decisions[candidate_id] = decision_payload
        elif event_type == "candidate_revised":
            revised = payload.get("revised_candidate")
            if isinstance(revised, dict) and isinstance(revised.get("candidate_id"), str):
                candidates[revised["candidate_id"]] = revised
        elif event_type == "candidate_evaluated":
            candidate_id = payload.get("candidate_id")
            metric_rows = payload.get("metrics", [])
            if isinstance(candidate_id, str) and isinstance(metric_rows, list):
                metrics[candidate_id] = [
                    row for row in metric_rows if isinstance(row, dict)
                ]

    exported: list[dict[str, Any]] = []
    excluded: dict[str, str] = {}
    for candidate_id, candidate in candidates.items():
        decision = decisions.get(candidate_id)
        metric_rows = metrics.get(candidate_id)
        if decision is None:
            excluded[candidate_id] = "not_reviewed"
            continue
        if decision.get("status") != "accept":
            excluded[candidate_id] = f"review_{decision.get('status', 'unknown')}"
            continue
        if not metric_rows:
            excluded[candidate_id] = "not_evaluated"
            continue

        hypothesis = hypotheses.get(candidate.get("hypothesis_id"), {})
        metric_map = {
            metric.get("name"): metric.get("value")
            for metric in metric_rows
            if isinstance(metric.get("name"), str)
        }
        method_tags = candidate.get("method_tags", [])
        if not isinstance(method_tags, list):
            method_tags = []
        parent_ids = candidate.get("parent_factor_ids", [])
        if not isinstance(parent_ids, list):
            parent_ids = []

        exported.append(
            {
                "种群编号": candidate_id,
                "公式": candidate.get("formula"),
                "家族": " / ".join(str(tag) for tag in method_tags) or "agent_generated",
                "经济意义": candidate.get("rationale", ""),
                "预期符号": candidate.get("expected_direction", 1),
                "状态": "待人工冻结",
                "父因子": parent_ids,
                "假设编号": candidate.get("hypothesis_id"),
                "研究员": candidate.get("researcher_id"),
                "研究假设": hypothesis.get("title", ""),
                "经济机制": hypothesis.get("economic_mechanism", ""),
                "Reviewer": {
                    "状态": decision.get("status"),
                    "评语": decision.get("rationale", ""),
                    "关注点": decision.get("concerns", []),
                },
                "评测": metric_map,
                "评测明细": metric_rows,
            }
        )

    exported.sort(key=lambda item: item["种群编号"])
    return {
        "版本": 1,
        "实验轮次": round_id,
        "来源账本": path.name,
        "来源账本SHA256": _sha256(path),
        "导出规则": (
            "只导出 Reviewer=accept 且已完成确定性数值评测的候选；"
            "所有候选状态均为待人工冻结，不代表已晋级或有效。"
        ),
        "候选数": len(exported),
        "排除数": len(excluded),
        "排除原因": excluded,
        "因子": exported,
    }


def export_candidate_pool_report(
    ledger_path: str | Path,
    output_path: str | Path,
) -> Path:
    report = build_candidate_pool_report(ledger_path)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return destination
