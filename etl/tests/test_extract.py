import json

import pytest

from etl.extract import JsonlSource, watermark_for


def _row(record_id, timestamp="2025-01-01T00:00:00Z"):
    return {
        "source_system": "oms",
        "source_record_id": record_id,
        "ingested_at": timestamp,
        "entity": "sales",
    }


def test_extract_uses_inclusive_timestamp_tiebreaker_and_deduplicates(tmp_path):
    source_path = tmp_path / "oms.jsonl"
    source_path.write_text(
        "\n".join(
            json.dumps(row)
            for row in [
                _row("a"),
                _row("b"),
                _row("b"),
                _row("c", "2025-01-01T00:00:01Z"),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    rows = JsonlSource("oms", source_path).extract(
        {
            "source_system": "oms",
            "ingested_at": "2025-01-01T00:00:00Z",
            "source_record_id": "a",
        }
    )
    assert [row["source_record_id"] for row in rows] == ["b", "c"]
    watermark = watermark_for(rows)
    assert watermark is not None
    assert watermark["source_record_id"] == "c"


def test_extract_rejects_timezone_naive_watermark(tmp_path):
    source_path = tmp_path / "oms.jsonl"
    source_path.write_text(json.dumps(_row("a")) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="UTC offset"):
        JsonlSource("oms", source_path).extract(
            {
                "source_system": "oms",
                "ingested_at": "2025-01-01T00:00:00",
                "source_record_id": "a",
            }
        )


def test_watermark_is_none_for_empty_batch():
    assert watermark_for([]) is None
