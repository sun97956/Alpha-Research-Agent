"""Evidence-based factor lifecycle state machine.

Only post-birth out-of-sample observations may affect lifecycle state.
The module is deterministic and does not call an LLM.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

LifecycleStatus = Literal["PROVISIONAL", "ACTIVE", "WATCH", "QUARANTINE", "RETIRED"]


def _period(value: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"period_start must be an ISO date: {value!r}") from exc


@dataclass(frozen=True)
class OOSObservation:
    """One non-overlapping post-birth OOS block.

    mean_rank_ic and positive_day_ratio are direction-adjusted to the factor's
    predeclared expected direction.
    """

    period_id: str
    period_start: str
    period_end: str
    mean_rank_ic: float
    hac_t_stat: float
    positive_day_ratio: float
    coverage: float
    trading_days: int

    def __post_init__(self) -> None:
        if not isinstance(self.period_id, str) or not self.period_id.strip():
            raise ValueError("period_id must be non-empty")
        start, end = _period(self.period_start), _period(self.period_end)
        if end < start:
            raise ValueError("period_end must not precede period_start")
        for name in ("mean_rank_ic", "hac_t_stat", "positive_day_ratio", "coverage"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise ValueError(f"{name} must be a finite numeric value")
        if not 0 <= self.positive_day_ratio <= 1:
            raise ValueError("positive_day_ratio must be in [0, 1]")
        if not 0 <= self.coverage <= 1:
            raise ValueError("coverage must be in [0, 1]")
        if (
            isinstance(self.trading_days, bool)
            or not isinstance(self.trading_days, int)
            or self.trading_days <= 0
        ):
            raise ValueError("trading_days must be a positive integer")


@dataclass(frozen=True)
class FactorLifecycleRecord:
    factor_id: str
    formula: str
    born_at: str
    birth_period_end: str
    status: LifecycleStatus = "PROVISIONAL"
    expected_direction: int = 1
    observations: tuple[OOSObservation, ...] = ()
    transition_history: tuple[dict, ...] = ()
    updated_at: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    def __post_init__(self) -> None:
        if (
            not isinstance(self.factor_id, str)
            or not self.factor_id.strip()
            or not isinstance(self.formula, str)
            or not self.formula.strip()
            or not isinstance(self.born_at, str)
            or not self.born_at.strip()
        ):
            raise ValueError("factor_id, formula, and born_at must be non-empty strings")
        _period(self.birth_period_end)
        if self.status not in ("PROVISIONAL", "ACTIVE", "WATCH", "QUARANTINE", "RETIRED"):
            raise ValueError(f"unsupported lifecycle status: {self.status}")
        if (
            isinstance(self.expected_direction, bool)
            or self.expected_direction not in (-1, 1)
        ):
            raise ValueError("expected_direction must be -1 or +1")


@dataclass(frozen=True)
class LifecyclePolicy:
    min_trading_days_per_period: int = 60
    min_coverage: float = 0.80
    activation_periods: int = 3
    activation_positive_ratio: float = 2 / 3
    activation_hac_t_min: float = 1.96
    quarantine_consecutive_negative_periods: int = 2
    retire_consecutive_negative_periods: int = 3
    recovery_positive_periods: int = 3

    def __post_init__(self) -> None:
        if self.min_trading_days_per_period < 1 or self.activation_periods < 1:
            raise ValueError("period and trading-day requirements must be positive")
        if not 0 <= self.min_coverage <= 1:
            raise ValueError("min_coverage must be in [0, 1]")
        if not 0 <= self.activation_positive_ratio <= 1:
            raise ValueError("activation_positive_ratio must be in [0, 1]")
        if self.activation_hac_t_min < 0:
            raise ValueError("activation_hac_t_min cannot be negative")
        if (
            self.quarantine_consecutive_negative_periods < 1
            or self.retire_consecutive_negative_periods
            < self.quarantine_consecutive_negative_periods
            or self.recovery_positive_periods < 1
        ):
            raise ValueError(
                "negative-period thresholds must be positive and retirement "
                "cannot precede quarantine"
            )


def _qualified(obs: OOSObservation, policy: LifecyclePolicy) -> bool:
    return (
        obs.trading_days >= policy.min_trading_days_per_period
        and obs.coverage >= policy.min_coverage
    )


def _transition(
    record: FactorLifecycleRecord,
    status: LifecycleStatus,
    reason: str,
) -> FactorLifecycleRecord:
    if status == record.status:
        return record
    event = {
        "from": record.status,
        "to": status,
        "reason": reason,
        "at": datetime.now(UTC).isoformat(),
    }
    return FactorLifecycleRecord(
        factor_id=record.factor_id,
        formula=record.formula,
        born_at=record.born_at,
        birth_period_end=record.birth_period_end,
        status=status,
        expected_direction=record.expected_direction,
        observations=record.observations,
        transition_history=record.transition_history + (event,),
    )


def apply_oos_observation(
    record: FactorLifecycleRecord,
    observation: OOSObservation,
    policy: LifecyclePolicy | None = None,
) -> FactorLifecycleRecord:
    """Append one valid post-birth OOS block and derive the next lifecycle state."""
    policy = policy or LifecyclePolicy()
    if record.status == "RETIRED":
        raise ValueError("RETIRED is terminal; no further lifecycle updates are accepted")
    if observation.period_id in {item.period_id for item in record.observations}:
        raise ValueError(f"duplicate OOS period_id: {observation.period_id}")
    if _period(observation.period_start) <= _period(record.birth_period_end):
        raise ValueError("pre-birth or overlapping birth-period evidence is forbidden")
    if record.observations and _period(observation.period_start) <= _period(
        record.observations[-1].period_end
    ):
        raise ValueError("OOS observations must be chronological and non-overlapping")

    updated = FactorLifecycleRecord(
        factor_id=record.factor_id,
        formula=record.formula,
        born_at=record.born_at,
        birth_period_end=record.birth_period_end,
        status=record.status,
        expected_direction=record.expected_direction,
        observations=record.observations + (observation,),
        transition_history=record.transition_history,
    )
    valid = [item for item in updated.observations if _qualified(item, policy)]
    if not _qualified(observation, policy):
        return updated

    negative = (
        observation.mean_rank_ic < 0
        and observation.hac_t_stat <= -policy.activation_hac_t_min
    )
    consecutive_negative = 0
    for item in reversed(valid):
        if item.mean_rank_ic < 0 and item.hac_t_stat <= -policy.activation_hac_t_min:
            consecutive_negative += 1
        else:
            break
    consecutive_positive = 0
    for item in reversed(valid):
        if item.mean_rank_ic > 0 and item.hac_t_stat > 0:
            consecutive_positive += 1
        else:
            break

    if updated.status == "RETIRED":
        return updated
    if updated.status == "QUARANTINE":
        if consecutive_negative >= policy.retire_consecutive_negative_periods:
            return _transition(updated, "RETIRED", "persistent_negative_oos_evidence")
        if consecutive_positive >= policy.recovery_positive_periods:
            return _transition(updated, "WATCH", "repeated_positive_oos_recovery")
        return updated
    if consecutive_negative >= policy.quarantine_consecutive_negative_periods:
        return _transition(updated, "QUARANTINE", "consecutive_significantly_negative_oos_blocks")
    if updated.status == "PROVISIONAL":
        activation_sample = valid[-policy.activation_periods:]
        if (
            len(activation_sample) == policy.activation_periods
            and sum(item.mean_rank_ic > 0 for item in activation_sample) / len(activation_sample)
                >= policy.activation_positive_ratio
            and sum(item.mean_rank_ic for item in activation_sample) > 0
            and sum(item.hac_t_stat for item in activation_sample) / len(activation_sample)
                >= policy.activation_hac_t_min
        ):
            return _transition(updated, "ACTIVE", "minimum_multi_period_oos_evidence_met")
    if updated.status == "ACTIVE" and negative:
        return _transition(updated, "WATCH", "new_significantly_negative_oos_block")
    if updated.status == "WATCH" and consecutive_positive >= policy.recovery_positive_periods:
        return _transition(updated, "ACTIVE", "repeated_positive_oos_recovery")
    return updated


def save_lifecycle_record(record: FactorLifecycleRecord, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(asdict(record), ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return destination


def load_lifecycle_record(path: str | Path) -> FactorLifecycleRecord:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    payload["observations"] = tuple(
        OOSObservation(**item) for item in payload.get("observations", [])
    )
    payload["transition_history"] = tuple(payload.get("transition_history", []))
    return FactorLifecycleRecord(**payload)


def export_frozen_pool(records: list[FactorLifecycleRecord], output_path: str | Path) -> Path:
    """Export ACTIVE factors only; include evidence and source formula lineage."""
    active = [record for record in records if record.status == "ACTIVE"]
    ids = [record.factor_id for record in active]
    if len(ids) != len(set(ids)):
        raise ValueError("factor_id values must be unique")
    payload = {
        "版本": 2,
        "冻结时间": datetime.now(UTC).isoformat(),
        "冻结规则": (
            "仅导出生命周期状态为 ACTIVE 的因子；"
            "状态由出生后的 OOS 证据按 LifecyclePolicy 推导。"
        ),
        "候选数": len(records),
        "冻结因子数": len(active),
        "因子": [
            {
                "种群编号": record.factor_id,
                "公式": record.formula,
                "状态": "ACTIVE",
                "出生时间": record.born_at,
                "出生样本期截止": record.birth_period_end,
                "预期符号": record.expected_direction,
                "OOS证据": [asdict(item) for item in record.observations],
                "状态变更历史": list(record.transition_history),
            }
            for record in sorted(active, key=lambda item: item.factor_id)
        ],
    }
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return destination



def lifecycle_record_path(root: str | Path, factor_id: str) -> Path:
    """Return a deterministic, filesystem-safe path for one factor lifecycle record."""
    if not isinstance(factor_id, str) or not factor_id.strip():
        raise ValueError("factor_id must be a non-empty string")
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", factor_id).strip("._-") or "factor"
    digest = hashlib.sha256(factor_id.encode("utf-8")).hexdigest()[:12]
    return Path(root) / f"{slug[:80]}-{digest}.json"
