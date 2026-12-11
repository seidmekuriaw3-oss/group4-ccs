"""DMS mock/source feed adapter."""

from pathlib import Path
from typing import Any

from etl.extract import JsonlSource


def extract_dms(
    path: Path, watermark: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    return JsonlSource("dms", path).extract(watermark)
