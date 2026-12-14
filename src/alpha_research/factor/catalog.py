"""Load a compact, auditable seed-factor catalog from a V1 population JSON."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SeedFactor:
    factor_id: str
    formula: str
    family: str | None = None
    economic_meaning: str | None = None
    expected_direction: int | None = None


def load_seed_catalog(
    path: str | Path,
    active_only: bool = True,
) -> tuple[SeedFactor, ...]:
    """Load the active seed factors from a V1 population or a plain JSON list."""
    source = Path(path)
    with source.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)

    if isinstance(payload, list):
        entries = payload
    elif isinstance(payload, dict):
        entries = payload.get("因子", payload.get("factors"))
    else:
        entries = None
    if not isinstance(entries, list):
        raise ValueError("seed pool must be a JSON list or contain 因子/factors")

    factors: list[SeedFactor] = []
    seen_ids: set[str] = set()
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"seed factor at index {index} must be a JSON object")
        status = entry.get("状态", entry.get("status"))
        if active_only and status is not None and status not in ("在池", "ACTIVE"):
            continue

        raw_id = entry.get("种群编号", entry.get("编号", entry.get("id")))
        raw_formula = entry.get("公式", entry.get("formula"))
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError(f"seed factor at index {index} is missing its ID")
        if not isinstance(raw_formula, str) or not raw_formula.strip():
            raise ValueError(f"seed factor {raw_id} is missing its formula")
        if raw_id in seen_ids:
            raise ValueError(f"duplicate seed factor ID: {raw_id}")
        seen_ids.add(raw_id)

        raw_direction = entry.get("预期符号", entry.get("expected_direction"))
        if raw_direction is not None:
            if isinstance(raw_direction, bool) or raw_direction not in (-1, 1):
                raise ValueError(f"seed factor {raw_id} has invalid expected direction")
            raw_direction = int(raw_direction)

        family = entry.get("家族", entry.get("family"))
        meaning = entry.get("经济意义", entry.get("economic_meaning"))
        factors.append(
            SeedFactor(
                factor_id=raw_id,
                formula=raw_formula,
                family=family if isinstance(family, str) else None,
                economic_meaning=meaning if isinstance(meaning, str) else None,
                expected_direction=raw_direction,
            )
        )
    return tuple(factors)


def seed_catalog_to_prompt(factors: tuple[SeedFactor, ...]) -> list[dict[str, Any]]:
    """Return a JSON-serializable view without experiment result metrics."""
    return [asdict(factor) for factor in factors]
