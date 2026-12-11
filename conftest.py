from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from testcontainers.core.container import DockerContainer
from testcontainers.core.image import DockerImage
from testcontainers.core.wait_strategies import LogMessageWaitStrategy


ROOT = Path(__file__).resolve().parent
TEST_IMAGE = "group4-ccs-test-postgres:16"
TEST_USER = "ccs_test"
TEST_PASSWORD = "ci-only-not-secret"
TEST_DATABASE = "ccs"


@pytest.fixture(scope="session")
def postgres_database_url() -> str:
    """Start a disposable PostgreSQL 16 database with the project migrations."""
    image = DockerImage(path=ROOT, tag=TEST_IMAGE, clean_up=False)
    image.build()

    container = DockerContainer(
        TEST_IMAGE,
        command=[
            "postgres",
            "-c",
            "timezone=UTC",
            "-c",
            "shared_preload_libraries=pg_stat_statements,pgaudit",
            "-c",
            "pgaudit.log=ddl,role,write",
            "-c",
            "pgaudit.log_parameter=off",
            "-c",
            "pgaudit.log_relation=on",
        ],
        env={
            "POSTGRES_DB": TEST_DATABASE,
            "POSTGRES_USER": TEST_USER,
            "POSTGRES_PASSWORD": TEST_PASSWORD,
            "TZ": "UTC",
        },
        volumes=[
            (str(ROOT / "sql" / "migrations"), "/docker-entrypoint-initdb.d", "ro"),
            (str(ROOT / "sql" / "procedures"), "/opt/group4-ccs/sql/procedures", "ro"),
            (str(ROOT / "sql" / "functions"), "/opt/group4-ccs/sql/functions", "ro"),
        ],
    )
    container.with_exposed_ports(5432)
    container.waiting_for(
        LogMessageWaitStrategy(
            "PostgreSQL init process complete"
        ).with_startup_timeout(180)
    )
    container.start()

    try:
        for sql_file in (
            "data_quality_checks.sql",
            "etl_run_batch.sql",
        ):
            result = container.exec(
                [
                    "psql",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-U",
                    TEST_USER,
                    "-d",
                    TEST_DATABASE,
                    "-f",
                    f"/opt/group4-ccs/sql/procedures/{sql_file}",
                ]
            )
            assert result.exit_code == 0, result.output.decode()

        result = container.exec(
            [
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                TEST_USER,
                "-d",
                TEST_DATABASE,
                "-f",
                "/opt/group4-ccs/sql/functions/analytics_functions.sql",
            ]
        )
        assert result.exit_code == 0, result.output.decode()

        yield (
            f"postgresql://{TEST_USER}:{TEST_PASSWORD}@"
            f"{container.get_container_host_ip()}:"
            f"{container.get_exposed_port(5432)}/{TEST_DATABASE}"
        )
    finally:
        container.stop()


@pytest.fixture
def write_jsonl(tmp_path: Path):
    def write(name: str, rows: list[dict[str, Any]]) -> Path:
        path = tmp_path / name
        path.write_text(
            "".join(json.dumps(row) + "\n" for row in rows),
            encoding="utf-8",
        )
        return path

    return write
