#!/usr/bin/env python3
"""Parametrized tests for ``build_package_builder_lane_contract``.

Covers every conditional branch of the contract builder added in PR #127 and
asserts on the exact ``command`` list contents (not just file existence) so
regressions in flag ordering, the ``--`` separator (P1-2 security fix), or the
returned schema shape are caught immediately.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_QUEUE_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp_queue.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("gapp_queue", GAPP_QUEUE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


gapp_queue = _load_module()
build_package_builder_lane_contract = gapp_queue.build_package_builder_lane_contract


JOB_ID = "job-test-001"
GOAL_ID = "goal-test-001"
INTENT = "build a focus timer app"


def _call(tmp_path: Path, *, options: dict | None = None, intent: str = INTENT) -> dict:
    return build_package_builder_lane_contract(
        root=tmp_path,
        job_id=JOB_ID,
        goal_id=GOAL_ID,
        intent=intent,
        options=options,
    )


# ---------------------------------------------------------------------------
# 1. Default options
# ---------------------------------------------------------------------------


def test_default_options_command_layout(tmp_path: Path):
    contract = _call(tmp_path, options=None)
    command = contract["command"]

    # Prefix: python -m gapp generate --platform both --output-dir ... --run-id <id> --json
    assert command[0] == sys.executable
    assert command[1].endswith("/bin/gapp")
    assert command[2] == "generate"
    assert "--platform" in command
    assert command[command.index("--platform") + 1] == "both"
    assert "--output-dir" in command
    assert "--run-id" in command
    assert command[command.index("--run-id") + 1] == JOB_ID
    assert "--json" in command

    # Default acceptance flag present
    assert "--acceptance" in command

    # Optional flags absent by default
    assert "--ios-simulator-target" not in command
    assert "--emulator" not in command
    assert "--allow-blocked-acceptance" not in command
    assert "--advisory-package-readiness-gates" not in command

    # Tail must be exactly ['--', intent]
    assert command[-2:] == ["--", INTENT]


# ---------------------------------------------------------------------------
# 2. Parametrized branch coverage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "options, expected_present, expected_absent",
    [
        pytest.param(
            {"platform": "ios", "ios_simulator_target": "iPhone 15"},
            [("--platform", "ios"), ("--ios-simulator-target", "iPhone 15"), ("--acceptance", None)],
            ["--allow-blocked-acceptance", "--advisory-package-readiness-gates"],
            id="ios-with-simulator-target",
        ),
        pytest.param(
            {"acceptance_required": False, "emulator": "Pixel_7"},
            [],
            ["--acceptance", "--emulator", "--allow-blocked-acceptance", "--advisory-package-readiness-gates"],
            id="acceptance-disabled-skips-emulator",
        ),
        pytest.param(
            {"acceptance_required": True, "emulator": "Pixel_7"},
            [("--acceptance", None), ("--emulator", "Pixel_7")],
            ["--allow-blocked-acceptance", "--advisory-package-readiness-gates"],
            id="acceptance-with-emulator",
        ),
        pytest.param(
            {"allow_blocked_acceptance": True},
            [("--allow-blocked-acceptance", None), ("--acceptance", None)],
            ["--advisory-package-readiness-gates"],
            id="allow-blocked-acceptance",
        ),
        pytest.param(
            {"advisory_package_readiness_gates": True},
            [("--advisory-package-readiness-gates", None), ("--acceptance", None)],
            ["--allow-blocked-acceptance"],
            id="advisory-readiness-gates",
        ),
        pytest.param(
            {
                "platform": "android",
                "acceptance_required": True,
                "allow_blocked_acceptance": True,
                "advisory_package_readiness_gates": True,
            },
            [
                ("--platform", "android"),
                ("--acceptance", None),
                ("--allow-blocked-acceptance", None),
                ("--advisory-package-readiness-gates", None),
            ],
            [],
            id="all-flags-combined",
        ),
    ],
)
def test_command_branches(tmp_path: Path, options, expected_present, expected_absent):
    contract = _call(tmp_path, options=options)
    command = contract["command"]

    for flag, value in expected_present:
        assert flag in command, f"expected {flag} in command, got {command}"
        if value is not None:
            assert command[command.index(flag) + 1] == value, (
                f"expected {flag}={value!r}, got {command}"
            )

    for flag in expected_absent:
        assert flag not in command, f"expected {flag} NOT in command, got {command}"

    # Every branch must still terminate option parsing before the intent
    assert command[-2:] == ["--", INTENT]


# ---------------------------------------------------------------------------
# 3. All flags must precede the `--` separator
# ---------------------------------------------------------------------------


def test_all_flags_precede_separator(tmp_path: Path):
    options = {
        "platform": "ios",
        "ios_simulator_target": "iPhone 15",
        "acceptance_required": True,
        "emulator": "Pixel_7",
        "allow_blocked_acceptance": True,
        "advisory_package_readiness_gates": True,
    }
    command = _call(tmp_path, options=options)["command"]

    sep = command.index("--")
    for flag in (
        "--platform",
        "--output-dir",
        "--run-id",
        "--json",
        "--ios-simulator-target",
        "--acceptance",
        "--emulator",
        "--allow-blocked-acceptance",
        "--advisory-package-readiness-gates",
    ):
        assert flag in command, flag
        assert command.index(flag) < sep, f"{flag} must appear before '--'"


# ---------------------------------------------------------------------------
# 4. Returned dict schema
# ---------------------------------------------------------------------------


def test_return_dict_schema(tmp_path: Path):
    contract = _call(tmp_path, options={"platform": "android", "acceptance_required": False})

    expected_keys = {
        "schema_version",
        "job_id",
        "goal_id",
        "status",
        "mode",
        "entrypoint",
        "platform",
        "acceptance_required",
        "output_dir",
        "command",
        "required_after",
        "required_before",
        "claim_boundary",
    }
    assert expected_keys <= set(contract.keys()), contract.keys()

    assert contract["schema_version"] == "gapp-package-builder-lane.v1"
    assert contract["job_id"] == JOB_ID
    assert contract["goal_id"] == GOAL_ID
    assert contract["status"] == "planned"
    assert contract["mode"] == "internal_goal_mode_execution_lane"
    assert contract["entrypoint"] == "gapp generate"
    assert contract["platform"] == "android"
    assert contract["acceptance_required"] is False
    assert contract["output_dir"] == str(tmp_path / "package_builder_output")
    assert isinstance(contract["command"], list)
    assert isinstance(contract["required_after"], list) and contract["required_after"]
    assert isinstance(contract["required_before"], list) and contract["required_before"]
    assert "internal package-builder lane" in contract["claim_boundary"]


def test_default_platform_is_both_when_options_empty(tmp_path: Path):
    contract = _call(tmp_path, options={})
    assert contract["platform"] == "both"
    assert contract["acceptance_required"] is True


# ---------------------------------------------------------------------------
# 5. Security: P1-2 fix — `--` separator must precede any flag-like intent
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "malicious_intent",
    [
        "--source-repo-public",
        "--platform=android --output-dir=/tmp/evil",
        "-rf /",
        "--json --acceptance",
    ],
)
def test_intent_with_flag_like_content_is_separated(tmp_path: Path, malicious_intent: str):
    contract = _call(tmp_path, options=None, intent=malicious_intent)
    command = contract["command"]

    # The separator must be present, and the intent must be the very last token,
    # immediately preceded by '--' so downstream argv parsers treat it positionally.
    assert "--" in command
    assert command[-1] == malicious_intent
    assert command[-2] == "--"

    # The flag-like intent must NOT appear earlier in the command (no duplication
    # that could be parsed as a real flag).
    assert command.count(malicious_intent) == 1
