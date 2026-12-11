from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
PITR_SCRIPT = ROOT / "ops" / "backup" / "pitr_restore.sh"


def _bash_path(path: Path, bash: str) -> str:
    if os.name == "nt" and Path(bash).parent.name.lower() == "system32":
        drive = path.drive.lower().rstrip(":")
        return f"/mnt/{drive}/{path.as_posix().split(':/', 1)[1]}"
    return path.as_posix()


def test_pitr_restore_script_has_valid_bash_syntax() -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is required for the PITR operational test")
    result = subprocess.run(
        [bash, "-n", _bash_path(PITR_SCRIPT, bash)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_pitr_restore_script_preserves_live_pgdata_and_pauses() -> None:
    script = PITR_SCRIPT.read_text(encoding="utf-8")
    assert "recovery_target_action = 'pause'" in script
    assert "restore_dir" in script
    assert "/var/lib/postgresql/data" not in script
    assert "pg_verifybackup" in script


@pytest.mark.skipif(
    not os.getenv("CCS_PITR_TEST_BACKUP")
    or not os.getenv("RECOVERY_TARGET_TIME"),
    reason="Set CCS_PITR_TEST_BACKUP and RECOVERY_TARGET_TIME for opt-in PITR",
)
def test_opt_in_pitr_recovery() -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is required for the PITR operational test")
    subprocess.run(
        [
            bash,
            _bash_path(PITR_SCRIPT, bash),
            os.environ["CCS_PITR_TEST_BACKUP"],
        ],
        cwd=ROOT,
        env=os.environ.copy(),
        check=True,
        timeout=300,
    )