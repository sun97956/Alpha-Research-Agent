"""Append-only JSONL journal for auditable research rounds."""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _json_ready(value: Any) -> Any:
    if is_dataclass(value):
        return _json_ready(asdict(value))
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return value


class JsonlJournal:
    """Write one immutable event per line; no existing event is overwritten."""

    def __init__(self, path: str | Path, round_id: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.round_id = round_id

    def append(self, event_type: str, payload: Any) -> None:
        if not event_type.strip():
            raise ValueError("event_type must be a non-empty string")
        event = {
            "event_id": uuid.uuid4().hex,
            "round_id": self.round_id,
            "timestamp": datetime.now(UTC).isoformat(),
            "event_type": event_type,
            "payload": _json_ready(payload),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
            handle.flush()

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        with self.path.open("r", encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]
