"""Environment-backed ETL configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote


@dataclass(frozen=True)
class Settings:
    database_url: str
    mock_data_dir: Path
    pipeline_name: str
    batch_size: int
    log_level: str

    def source_file(self, source_system: str) -> Path:
        configured = os.getenv("ETL_SOURCE_" + source_system.upper() + "_FILE")
        return (
            Path(configured)
            if configured
            else self.mock_data_dir / (source_system + ".jsonl")
        )


def load_settings() -> Settings:
    """Load runtime settings without embedding credentials in source."""
    database_url = os.getenv("CCS_DATABASE_URL")
    if not database_url:
        host, user, password = (
            os.getenv("PGHOST"),
            os.getenv("PGUSER"),
            os.getenv("PGPASSWORD"),
        )
        if host and user and password:
            database_url = "postgresql://{0}:{1}@{2}:{3}/{4}".format(
                quote(user, safe=""),
                quote(password, safe=""),
                host,
                os.getenv("PGPORT", "5432"),
                os.getenv("PGDATABASE", "ccs"),
            )
        else:
            database_url = ""
    batch_size = int(os.getenv("ETL_BATCH_SIZE", "10000"))
    if batch_size <= 0:
        raise ValueError("ETL_BATCH_SIZE must be a positive integer")
    return Settings(
        database_url=database_url,
        mock_data_dir=Path(os.getenv("ETL_MOCK_DATA_DIR", "data\\mock")),
        pipeline_name=os.getenv("ETL_PIPELINE_NAME", "group4_ccs"),
        batch_size=batch_size,
        log_level=os.getenv("ETL_LOG_LEVEL", "INFO").upper(),
    )
