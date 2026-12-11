"""Database quality checks and pre-staging quarantine."""

from __future__ import annotations

import json
import uuid
from typing import Any


def record_rejections(
    cursor: Any, run_id: uuid.UUID, rejected: list[dict[str, Any]]
) -> None:
    for item in rejected:
        row = item["row"]
        source_system = row.get("source_system")
        if source_system not in {"dms", "oms", "wms"}:
            source_system = "dms"
        cursor.execute(
            "CALL ccs.record_rejected_row(%s, %s, %s, %s, %s, %s, %s::jsonb)",
            (
                run_id,
                item["entity"],
                source_system,
                str(row.get("source_record_id") or "invalid-record"),
                item["check_name"],
                item["reason"],
                json.dumps(row, default=str),
            ),
        )


def run_quality_checks(cursor: Any, run_id: uuid.UUID, staged_rows: int) -> bool:
    cursor.execute(
        "CALL ccs.run_data_quality_checks(%s, %s, %s)",
        (run_id, staged_rows, False),
    )
    result = cursor.fetchone()
    if result is None:
        raise RuntimeError("run_data_quality_checks returned no status")
    return bool(result[0])
