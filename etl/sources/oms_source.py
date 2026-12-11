"""OMS mock/source feed adapter."""

from pathlib import Path
from typing import Any

from etl.extract import JsonlSource


def extract_oms(
    path: Path, watermark: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    return JsonlSource("oms", path).extract(watermark)
