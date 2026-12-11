"""Shared deterministic mock-feed generation utilities."""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def emit(
    path: Path,
    source_system: str,
    records: list[dict[str, Any]],
    seed: int,
    duplicate_rate: float,
    invalid_rate: float,
    late_rate: float,
) -> int:
    rng = random.Random(seed)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    output: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        row = dict(record)
        row["source_system"] = source_system
        row["source_record_id"] = "{0}-{1:08d}".format(source_system, index + 1)
        ingested = now - timedelta(seconds=len(records) - index)
        updated = (
            ingested - timedelta(days=30) if rng.random() < late_rate else ingested
        )
        row["ingested_at"] = stamp(ingested)
        row["source_updated_at"] = row.get("source_updated_at") or stamp(updated)
        if rng.random() < invalid_rate:
            for field in ("customer_id", "product_id", "warehouse_id", "order_id"):
                if field in row:
                    row[field] = None
                    break
            else:
                row["currency_code"] = "BAD"
        output.append(row)
        if rng.random() < duplicate_rate:
            duplicate = dict(row)
            duplicate["source_record_id"] += "-dup"
            output.append(duplicate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as destination:
        for row in output:
            destination.write(json.dumps(row, separators=(",", ":")) + "\n")
    return len(output)


def validate_rates(*rates: float) -> None:
    if any(rate < 0 or rate > 1 for rate in rates):
        raise ValueError("mock event rates must be between 0 and 1")
