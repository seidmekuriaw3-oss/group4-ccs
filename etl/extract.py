"""Watermark-aware JSON Lines source extraction."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


def parse_utc(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise ValueError("timestamp must be an ISO-8601 string")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def _read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    "invalid JSON at {0}:{1}".format(path, line_number)
                ) from error
            if not isinstance(row, dict):
                raise ValueError(
                    "source row at {0}:{1} must be a JSON object".format(
                        path, line_number
                    )
                )
            yield row


class JsonlSource:
    """Extract one source feed in C7's deterministic watermark order."""

    def __init__(self, source_system: str, path: Path) -> None:
        if source_system not in {"dms", "oms", "wms"}:
            raise ValueError("unsupported source system: " + source_system)
        self.source_system = source_system
        self.path = path

    def extract(self, watermark: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        cursor = None
        if watermark:
            if watermark.get("source_system") != self.source_system:
                raise ValueError("watermark source_system does not match source")
            cursor = (
                parse_utc(watermark["ingested_at"]),
                str(watermark["source_record_id"]),
            )
        rows: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for row in _read_jsonl(self.path):
            if row.get("source_system") != self.source_system:
                raise ValueError(
                    "source file contains a record for another source system"
                )
            record_id = row.get("source_record_id")
            if not isinstance(record_id, str) or not record_id:
                raise ValueError("source_record_id must be a non-empty string")
            if record_id in seen_ids:
                continue
            seen_ids.add(record_id)
            instant = parse_utc(row.get("ingested_at"))
            if cursor is None or (instant, record_id) > cursor:
                rows.append(row)
        rows.sort(
            key=lambda row: (parse_utc(row["ingested_at"]), row["source_record_id"])
        )
        return rows


def watermark_for(rows: list[dict[str, Any]]) -> dict[str, str] | None:
    if not rows:
        return None
    last = max(
        rows, key=lambda row: (parse_utc(row["ingested_at"]), row["source_record_id"])
    )
    instant = parse_utc(last["ingested_at"]).isoformat().replace("+00:00", "Z")
    return {
        "ingested_at": instant,
        "source_system": str(last["source_system"]),
        "source_record_id": str(last["source_record_id"]),
    }
