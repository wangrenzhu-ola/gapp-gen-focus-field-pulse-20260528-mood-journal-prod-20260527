#!/usr/bin/env python3
"""Tests for `gapp brief` (issue-139 OMX pipeline hand-off, U1)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills/flutter-app-generator/gapp.py"


def load_gapp_module():
    spec = importlib.util.spec_from_file_location("gapp_module", GAPP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def minimal_appspec() -> dict:
    return {
        "version": 1,
        "name": "focus_timer",
        "app": {
            "display_name": "Focus Timer",
            "category": "productivity",
            "template": "single_tool_utility",
            "platforms": ["android"],
            "bundle_id_hint": "com.example.focustimer",
        },
        "user_value": "Help users stay focused with pomodoro timers",
        "pages": [{"id": "home", "title": "Focus Timer", "purpose": "start/pause/reset"}],
        "flows": [{"id": "start_focus", "steps": ["open_home", "tap_start", "timer_runs"]}],
        "permissions": [],
        "assets": {"icon": "required", "launch_image": "required", "screenshots_min": 3},
        "store_metadata": {
            "short_description": "A simple focus timer.",
            "privacy_notes": "No tracking.",
        },
        "acceptance": [
            "app builds an APK",
            "APK opens to timer home screen",
        ],
    }


def write_appspec(tmp: Path, payload: dict, *, suffix: str = ".json") -> Path:
    path = tmp / f"appspec{suffix}"
    if suffix == ".json":
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        import yaml  # noqa: WPS433 — runtime import for yaml-only branch
        path.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def test_render_includes_all_five_sections(gapp) -> None:
    appspec = minimal_appspec()
    md, warnings = gapp.render_brief_markdown(
        appspec,
        appspec_ref="examples/appspec.focus-timer.yaml",
        feature_inventory_ref="feature_inventory.json",
        issue_url="https://example.test/issues/139",
    )
    for header in ("# Intent", "## Constraints", "## Acceptance Criteria", "## Out of Scope", "## Lineage"):
        assert header in md, header
    assert "Focus Timer" in md
    assert "Help users stay focused" in md
    assert "https://example.test/issues/139" in md
    assert warnings == [], warnings


def test_render_lists_multiple_platforms(gapp) -> None:
    appspec = minimal_appspec()
    appspec["app"]["platforms"] = ["android", "ios"]
    md, _ = gapp.render_brief_markdown(
        appspec,
        appspec_ref="x.json",
        feature_inventory_ref="feature_inventory.json",
    )
    assert "platforms: android, ios" in md, md


def test_render_warns_on_missing_user_value(gapp) -> None:
    appspec = minimal_appspec()
    appspec["user_value"] = ""
    md, warnings = gapp.render_brief_markdown(
        appspec,
        appspec_ref="x.json",
        feature_inventory_ref="feature_inventory.json",
    )
    assert "<unspecified>" in md
    assert any("user_value" in w for w in warnings), warnings


def test_render_warns_on_empty_acceptance(gapp) -> None:
    appspec = minimal_appspec()
    appspec["acceptance"] = []
    md, warnings = gapp.render_brief_markdown(
        appspec,
        appspec_ref="x.json",
        feature_inventory_ref="feature_inventory.json",
    )
    assert "must be filled before ralplan" in md
    assert any("acceptance" in w for w in warnings), warnings


def test_render_unsourced_issue_marker(gapp) -> None:
    appspec = minimal_appspec()
    md, _ = gapp.render_brief_markdown(
        appspec,
        appspec_ref="x.json",
        feature_inventory_ref="feature_inventory.json",
    )
    assert "issue: _unsourced_" in md, md


def test_render_appends_extra_out_of_scope(gapp) -> None:
    appspec = minimal_appspec()
    md, _ = gapp.render_brief_markdown(
        appspec,
        appspec_ref="x.json",
        feature_inventory_ref="feature_inventory.json",
        extra_out_of_scope=["multi-tenant", "offline mode"],
    )
    assert "- multi-tenant" in md
    assert "- offline mode" in md


def test_brief_command_writes_file(gapp) -> None:
    appspec = minimal_appspec()
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        appspec_path = write_appspec(tmp, appspec, suffix=".json")
        out_path = tmp / "nested" / "brief.md"
        args = argparse.Namespace(
            appspec=str(appspec_path),
            out=str(out_path),
            feature_inventory=None,
            issue=None,
            out_of_scope=None,
        )
        rc = gapp.brief(args)
        assert rc == 0
        assert out_path.exists()
        text = out_path.read_text(encoding="utf-8")
        assert "Focus Timer" in text


def test_brief_missing_appspec_raises_pipeline_error(gapp) -> None:
    args = argparse.Namespace(
        appspec="/tmp/does-not-exist-issue139.json",
        out=None,
        feature_inventory=None,
        issue=None,
        out_of_scope=None,
    )
    try:
        gapp.brief(args)
    except gapp.PipelineError as exc:
        assert "AppSpec not found" in str(exc)
    else:
        raise AssertionError("expected PipelineError for missing AppSpec")


def test_brief_missing_display_name_raises_pipeline_error(gapp) -> None:
    appspec = minimal_appspec()
    del appspec["app"]["display_name"]
    with tempfile.TemporaryDirectory() as tmp_str:
        appspec_path = write_appspec(Path(tmp_str), appspec, suffix=".json")
        args = argparse.Namespace(
            appspec=str(appspec_path),
            out=str(Path(tmp_str) / "brief.md"),
            feature_inventory=None,
            issue=None,
            out_of_scope=None,
        )
        try:
            gapp.brief(args)
        except gapp.PipelineError as exc:
            assert "display_name" in str(exc)
        else:
            raise AssertionError("expected PipelineError for missing display_name")


def test_brief_subcommand_in_parser(gapp) -> None:
    parser = gapp.build_parser()
    help_text = parser.format_help()
    assert "brief" in help_text


def test_brief_cli_via_bin_gapp() -> None:
    appspec = minimal_appspec()
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        appspec_path = write_appspec(tmp, appspec, suffix=".json")
        out_path = tmp / "brief.md"
        result = subprocess.run(
            [str(REPO_ROOT / "bin/gapp"), "brief", str(appspec_path), "--out", str(out_path)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert out_path.exists()
        assert "brief written to" in (result.stdout + result.stderr)


def main() -> int:
    gapp = load_gapp_module()
    test_render_includes_all_five_sections(gapp)
    test_render_lists_multiple_platforms(gapp)
    test_render_warns_on_missing_user_value(gapp)
    test_render_warns_on_empty_acceptance(gapp)
    test_render_unsourced_issue_marker(gapp)
    test_render_appends_extra_out_of_scope(gapp)
    test_brief_command_writes_file(gapp)
    test_brief_missing_appspec_raises_pipeline_error(gapp)
    test_brief_missing_display_name_raises_pipeline_error(gapp)
    test_brief_subcommand_in_parser(gapp)
    test_brief_cli_via_bin_gapp()
    print("PASS: gapp brief — render + CLI hand-off contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
