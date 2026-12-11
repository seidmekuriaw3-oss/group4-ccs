"""WMS mock/source feed adapter."""

from pathlib import Path
from typing import Any

from etl.extract import JsonlSource


def extract_wms(
    path: Path, watermark: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    return JsonlSource("wms", path).extract(watermark)
