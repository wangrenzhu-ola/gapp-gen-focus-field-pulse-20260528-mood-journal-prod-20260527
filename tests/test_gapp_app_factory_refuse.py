#!/usr/bin/env python3
"""Tests for issue-139 U3 hard-refuse of legacy /gapp App Factory dispatch surfaces.

Verifies that removed subcommands (`goal`, `route`, `queue`, `board`, `generate`)
produce argparse errors and that `brief` and `feature-inventory` still work.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills/flutter-app-generator/gapp.py"
BIN_GAPP = REPO_ROOT / "bin/gapp"


def load_gapp_module():
    spec = importlib.util.spec_from_file_location("gapp_module", GAPP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def gapp():
    return load_gapp_module()


def run_cli(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(BIN_GAPP), *args],
        cwd=cwd or REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_removed_subcommands_error() -> None:
    """Removed subcommands (goal, route, queue, board, generate) produce argparse errors."""
    for cmd in (["goal", "make an app"], ["route", "x"], ["queue", "submit", "x"], ["board"], ["generate", "--help"]):
        result = run_cli(cmd)
        assert result.returncode != 0, f"{cmd} should fail: {result.stdout}"
        combined = result.stdout + result.stderr
        assert "invalid choice" in combined or "unrecognized" in combined, f"{cmd}: {combined}"


def test_implicit_natural_language_no_longer_routes() -> None:
    """Unknown first arg surfaces as an argparse error."""
    result = run_cli(["make a pomodoro app"])
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "invalid choice" in combined or "unrecognized" in combined, combined


def test_brief_and_feature_inventory_help_still_work() -> None:
    for sub in ("brief", "feature-inventory"):
        result = run_cli([sub, "--help"])
        assert result.returncode == 0, (sub, result.stderr)


def test_run_subcommand_exists() -> None:
    result = run_cli(["run", "--help"])
    assert result.returncode == 0, result.stderr
    assert "production lane" in result.stdout.lower() or "intent" in result.stdout.lower()


def test_run_non_production_intent_refuses() -> None:
    """Non-production intents (no package/screenshot markers) are refused."""
    result = run_cli(["run", "make a simple calculator"])
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "legacy App Factory" in combined or "disabled" in combined, combined
