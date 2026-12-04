"""The ops scripts: shellcheck over all of them, and the secret handling end to end.

What needs root, systemd and the NAS mounts (the bootstrap steps) can only run on the NAS; there every
step prints one line, and a failure names the step.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

OPS = Path(__file__).resolve().parents[1]
ROOT = OPS.parent
SCRIPTS = sorted(OPS.glob("*.sh"))


def shellcheck() -> str:
    found = Path(sys.executable).with_name("shellcheck")
    return str(found) if found.exists() else (shutil.which("shellcheck") or "shellcheck")


def test_shellcheck_is_clean() -> None:
    result = subprocess.run([shellcheck(), "-x", *map(str, SCRIPTS)], cwd=ROOT,  # noqa: S603
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_scripts_are_executable() -> None:
    for script in SCRIPTS:
        if script.name != "lib.sh":
            assert script.stat().st_mode & stat.S_IXUSR, script.name


def bash(snippet: str, *args: str, conf: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", "-c", f"source {OPS / 'lib.sh'}; {snippet}", "_", *args],  # noqa: S603, S607
                          env={**os.environ, "TRAINING_CONF_DIR": str(conf)},
                          capture_output=True, text=True, check=False)


@pytest.mark.parametrize("value", [
    "abcdefgh", "A1b2C3d4E5f6", "0f9e8d7c-6b5a-4321-8765-0123456789ab", "eyJhbGci.eyJzdWIi.c2ln",
    "with+slash/and=equals", "dots.under_score~tilde:colon", "x" * 4096,
])
def test_usable_secrets(value: str, tmp_path: Path) -> None:
    assert bash('valid_secret "$1"', value, conf=tmp_path).returncode == 0


@pytest.mark.parametrize("value", [
    "", "short", "two words", "tab\there12", "line\nbreak12", "single'quote", 'double"quote',
    "back\\slash", "dollar$sign", "back`tick12", "ékezetes123", "x" * 4097,
])
def test_refused_secrets(value: str, tmp_path: Path) -> None:
    assert bash('valid_secret "$1"', value, conf=tmp_path).returncode == 1


def test_write_secret_replaces_only_its_own_line(tmp_path: Path) -> None:
    (tmp_path / "secrets.env").write_text("OTHER='keep'\nGARMIN_API_KEY='old'\n")
    assert bash('write_secret GARMIN_API_KEY "$1"', "new/value=+~", conf=tmp_path).returncode == 0
    secrets = tmp_path / "secrets.env"
    assert secrets.read_text() == "OTHER='keep'\nGARMIN_API_KEY='new/value=+~'\n"
    assert stat.S_IMODE(secrets.stat().st_mode) == 0o600
    assert not list(tmp_path.glob(".secrets.*"))


def set_secret(stdin: str, conf: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(OPS / "set-secret.sh"), "garmin"], input=stdin,  # noqa: S603
                          env={**os.environ, "TRAINING_CONF_DIR": str(conf)},
                          capture_output=True, text=True, check=False)


def test_set_secret_saves_without_showing_it(tmp_path: Path) -> None:
    result = set_secret("  KEYMARKER-0123456789 \n", tmp_path)
    assert result.returncode == 0, result.stdout
    assert "KEYMARKER" not in result.stdout + result.stderr
    assert (tmp_path / "secrets.env").read_text() == "GARMIN_API_KEY='KEYMARKER-0123456789'\n"
    assert "saved (20 characters)" in result.stdout


def test_set_secret_refuses_without_showing_it(tmp_path: Path) -> None:
    result = set_secret("KEYMARKER 0123456789'\n", tmp_path)
    assert result.returncode == 1
    assert "KEYMARKER" not in result.stdout + result.stderr
    assert not (tmp_path / "secrets.env").exists()


def test_set_secret_can_be_skipped(tmp_path: Path) -> None:
    result = set_secret("\n", tmp_path)
    assert result.returncode == 3
    assert not (tmp_path / "secrets.env").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="checks the refusal for non-root users")
@pytest.mark.parametrize("script", ["bootstrap.sh", "garmin-check.sh"])
def test_root_only_scripts_refuse_other_users(script: str) -> None:
    # Run by a relative path from another folder: the scripts must still find lib.sh.
    result = subprocess.run([f"ops/{script}", "--preflight"], cwd=ROOT, capture_output=True,  # noqa: S603
                            text=True, check=False)
    assert result.returncode == 2
    assert "as root" in result.stdout
