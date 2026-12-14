"""Local private/shared research memory with deterministic BM25 retrieval.

This is an auditable lexical baseline, not embedding-based semantic retrieval.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from alpha_research.core.schemas import ResearchMemoryEntry


@dataclass(frozen=True)
class MemorySearchResult:
    entry: ResearchMemoryEntry
    score: float
    matched_terms: tuple[str, ...]


def _tokens(text: str) -> list[str]:
    lowered = text.lower()
    tokens: list[str] = []
    for match in re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]{2,}", lowered):
        if re.fullmatch(r"[\u4e00-\u9fff]+", match):
            tokens.extend(match[index : index + 2] for index in range(len(match) - 1))
        else:
            tokens.append(match)
    return tokens


def _entry_from_dict(item: dict) -> ResearchMemoryEntry:
    item = dict(item)
    item["source_experiment_ids"] = tuple(item.get("source_experiment_ids", ()))
    item["evidence_refs"] = tuple(item.get("evidence_refs", ()))
    return ResearchMemoryEntry(**item)


class MemoryStore:
    """Append-only memory with owner-isolated private files and shared memory."""

    def __init__(self, root: str | Path = "memory") -> None:
        self.root = Path(root)

    def _private_path(self, owner_id: str) -> Path:
        digest = hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:16]
        return self.root / "private" / f"{digest}.jsonl"

    @property
    def _shared_path(self) -> Path:
        return self.root / "shared" / "memory.jsonl"

    @staticmethod
    def _read(path: Path) -> list[ResearchMemoryEntry]:
        if not path.exists():
            return []
        entries: list[ResearchMemoryEntry] = []
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    entries.append(_entry_from_dict(json.loads(line)))
                except Exception as exc:
                    raise ValueError(
                        f"invalid memory record in {path} at line {line_number}"
                    ) from exc
        return entries

    def append(self, entry: ResearchMemoryEntry) -> Path:
        if entry.visibility == "private":
            path = self._private_path(entry.owner_id)
        else:
            path = self._shared_path
        existing = self._read(path)
        if any(item.memory_id == entry.memory_id for item in existing):
            raise ValueError(f"duplicate memory_id in target visibility scope: {entry.memory_id}")

        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "memory_id": entry.memory_id,
            "owner_id": entry.owner_id,
            "visibility": entry.visibility,
            "entry_type": entry.entry_type,
            "content": entry.content,
            "source_experiment_ids": list(entry.source_experiment_ids),
            "evidence_refs": list(entry.evidence_refs),
            "created_at": entry.created_at,
        }
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            handle.flush()
        return path

    def search(
        self,
        owner_id: str,
        query: str,
        limit: int = 10,
        entry_types: Iterable[str] | None = None,
        include_shared: bool = True,
        include_private: bool = True,
    ) -> list[MemorySearchResult]:
        """Retrieve owner's private and shared memories using BM25 lexical ranking."""
        if not owner_id.strip():
            raise ValueError("owner_id must be non-empty")
        if limit < 1:
            raise ValueError("limit must be positive")

        entries = self._read(self._private_path(owner_id)) if include_private else []
        if include_shared:
            entries.extend(self._read(self._shared_path))

        # Never expose another owner's private entries, even if storage is malformed.
        entries = [
            entry
            for entry in entries
            if entry.visibility == "shared"
            or (entry.visibility == "private" and entry.owner_id == owner_id)
        ]
        allowed_types = set(entry_types) if entry_types is not None else None
        if allowed_types is not None:
            entries = [entry for entry in entries if entry.entry_type in allowed_types]
        if not entries:
            return []

        query_terms = set(_tokens(query))
        if not query_terms:
            recent = sorted(entries, key=lambda entry: entry.created_at, reverse=True)
            return [
                MemorySearchResult(entry=entry, score=0.0, matched_terms=())
                for entry in recent[:limit]
            ]

        documents = [
            _tokens(
                " ".join(
                    [
                        entry.entry_type,
                        entry.content,
                        " ".join(entry.evidence_refs),
                        " ".join(entry.source_experiment_ids),
                    ]
                )
            )
            for entry in entries
        ]
        frequencies = [Counter(document) for document in documents]
        lengths = [len(document) for document in documents]
        average_length = sum(lengths) / len(lengths) if lengths else 0.0

        document_frequency = {
            term: sum(1 for frequency in frequencies if frequency.get(term, 0) > 0)
            for term in query_terms
        }
        k1 = 1.5
        b = 0.75
        ranked: list[MemorySearchResult] = []
        for entry, frequency, length in zip(
            entries, frequencies, lengths, strict=True
        ):
            score = 0.0
            matched: list[str] = []
            for term in query_terms:
                term_frequency = frequency.get(term, 0)
                if not term_frequency:
                    continue
                matched.append(term)
                df = document_frequency[term]
                inverse_document_frequency = math.log(
                    1.0 + (len(entries) - df + 0.5) / (df + 0.5)
                )
                denominator = term_frequency + k1 * (
                    1.0 - b + b * length / max(average_length, 1.0)
                )
                score += (
                    inverse_document_frequency
                    * term_frequency
                    * (k1 + 1.0)
                    / denominator
                )
            if score > 0:
                ranked.append(
                    MemorySearchResult(
                        entry=entry,
                        score=float(score),
                        matched_terms=tuple(sorted(matched)),
                    )
                )

        ranked.sort(
            key=lambda result: (result.score, result.entry.created_at),
            reverse=True,
        )
        return ranked[:limit]

    def retrieve(
        self,
        owner_id: str,
        query: str,
        limit: int = 10,
        entry_types: Iterable[str] | None = None,
        include_shared: bool = True,
        include_private: bool = True,
    ) -> list[ResearchMemoryEntry]:
        return [
            result.entry
            for result in self.search(
                owner_id=owner_id,
                query=query,
                limit=limit,
                entry_types=entry_types,
                include_shared=include_shared,
                include_private=include_private,
            )
        ]
