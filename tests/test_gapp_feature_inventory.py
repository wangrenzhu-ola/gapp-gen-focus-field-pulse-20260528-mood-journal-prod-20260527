#!/usr/bin/env python3
"""Tests for `gapp feature-inventory` (issue-139 OMX pipeline hand-off, U2)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills/flutter-app-generator/gapp.py"
SCHEMA_PATH = REPO_ROOT / "docs/feature-inventory-schema.json"
FEATURE_ID_RE = re.compile(r"^F-(PG|FL|DM|PM|MD|AS|AC)-[0-9A-F]{6}$")


def load_gapp_module():
    spec = importlib.util.spec_from_file_location("gapp_module", GAPP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pomodoro_appspec() -> dict:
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
        "user_value": "Help users stay focused",
        "pages": [
            {"id": "home", "title": "Focus Timer", "purpose": "start/pause"},
            {"id": "history", "title": "History", "purpose": "Past sessions"},
        ],
        "flows": [
            {"id": "start_focus", "steps": ["open_home", "tap_start"]},
        ],
        "permissions": ["NOTIFICATIONS"],
        "assets": {"icon": "required", "launch_image": "required", "screenshots_min": 3},
        "store_metadata": {
            "short_description": "A focus timer.",
            "privacy_notes": "No tracking.",
        },
        "acceptance": ["app builds an APK"],
    }


def write_appspec(tmp: Path, payload: dict) -> Path:
    path = tmp / "appspec.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def assert_valid_feature_id(feature_id: str) -> None:
    assert FEATURE_ID_RE.match(feature_id), feature_id


def test_pomodoro_fixture_produces_seven_features(gapp) -> None:
    appspec = pomodoro_appspec()
    features, warnings = gapp.derive_feature_inventory(appspec)
    classes = [f["class"] for f in features]
    # 2 pages + 1 flow + 1 permission + 1 metadata + 1 assets + 1 acceptance = 7
    assert len(features) == 7, classes
    assert classes.count("page") == 2
    assert classes.count("flow") == 1
    assert classes.count("permission") == 1
    assert classes.count("metadata") == 1
    assert classes.count("assets") == 1
    assert classes.count("acceptance") == 1
    ids = {f["feature_id"] for f in features}
    assert len(ids) == len(features), "feature_ids must be unique"
    for feature in features:
        assert_valid_feature_id(feature["feature_id"])


def test_output_is_byte_deterministic(gapp) -> None:
    appspec = pomodoro_appspec()
    first, _ = gapp.derive_feature_inventory(appspec)
    second, _ = gapp.derive_feature_inventory(appspec)
    assert json.dumps(first, sort_keys=False) == json.dumps(second, sort_keys=False)


def test_flow_depends_on_resolved_pages(gapp) -> None:
    appspec = pomodoro_appspec()
    features, _ = gapp.derive_feature_inventory(appspec)
    page_ids = {f["feature_id"] for f in features if f["class"] == "page"}
    flows = [f for f in features if f["class"] == "flow"]
    assert flows, "expected at least one flow"
    flow = flows[0]
    assert flow["depends_on"], "flow should depend on the home page it references"
    for dep in flow["depends_on"]:
        assert dep in page_ids


def test_data_model_none_omits_feature(gapp) -> None:
    appspec = pomodoro_appspec()
    appspec["data_model"] = {"persistence": "none"}
    features, _ = gapp.derive_feature_inventory(appspec)
    classes = [f["class"] for f in features]
    assert "data_model" not in classes


def test_data_model_local_emits_feature(gapp) -> None:
    appspec = pomodoro_appspec()
    appspec["data_model"] = {"persistence": "local"}
    features, _ = gapp.derive_feature_inventory(appspec)
    classes = [f["class"] for f in features]
    assert classes.count("data_model") == 1


def test_empty_permissions_omits_class(gapp) -> None:
    appspec = pomodoro_appspec()
    appspec["permissions"] = []
    features, _ = gapp.derive_feature_inventory(appspec)
    classes = [f["class"] for f in features]
    assert "permission" not in classes


def test_empty_acceptance_produces_no_acceptance_features(gapp) -> None:
    appspec = pomodoro_appspec()
    appspec["acceptance"] = []
    features, _ = gapp.derive_feature_inventory(appspec)
    acceptance_features = [f for f in features if f["class"] == "acceptance"]
    assert acceptance_features == []
    page_features = [f for f in features if f["class"] == "page"]
    assert len(page_features) > 0


def test_appspec_refs_are_resolvable_json_pointers(gapp) -> None:
    appspec = pomodoro_appspec()
    features, _ = gapp.derive_feature_inventory(appspec)
    for feature in features:
        for ref in feature["appspec_refs"]:
            tokens = [t for t in ref.split("/") if t]
            cursor: object = appspec
            for token in tokens:
                if isinstance(cursor, list):
                    cursor = cursor[int(token)]
                elif isinstance(cursor, dict):
                    cursor = cursor[token]
                else:
                    raise AssertionError(f"unresolvable pointer: {ref}")
            assert cursor is not None


def test_brief_lineage_points_to_feature_inventory_path(gapp) -> None:
    """U1+U2 integration: Lineage section in brief must reference the
    feature_inventory.json filename used downstream."""
    appspec = pomodoro_appspec()
    md, _ = gapp.render_brief_markdown(
        appspec,
        appspec_ref="appspec.json",
        feature_inventory_ref="feature_inventory.json",
    )
    assert "feature_inventory: `feature_inventory.json`" in md


def test_command_writes_file_and_prints_path(gapp) -> None:
    appspec = pomodoro_appspec()
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        appspec_path = write_appspec(tmp, appspec)
        out_path = tmp / "feature_inventory.json"
        args = argparse.Namespace(appspec=str(appspec_path), out=str(out_path))
        rc = gapp.feature_inventory(args)
        assert rc == 0
        assert out_path.exists()
        data = json.loads(out_path.read_text(encoding="utf-8"))
        assert isinstance(data, list)
        assert data, "feature_inventory must be non-empty"


def test_schema_file_exists_and_parses() -> None:
    assert SCHEMA_PATH.exists(), SCHEMA_PATH
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema.get("type") == "array"
    assert schema["items"]["required"]


def test_cli_via_bin_gapp() -> None:
    appspec = pomodoro_appspec()
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)
        appspec_path = write_appspec(tmp, appspec)
        out_path = tmp / "feature_inventory.json"
        result = subprocess.run(
            [str(REPO_ROOT / "bin/gapp"), "feature-inventory", str(appspec_path), "--out", str(out_path)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert out_path.exists()
        assert "feature_inventory written to" in (result.stdout + result.stderr)


def main() -> int:
    gapp = load_gapp_module()
    test_pomodoro_fixture_produces_seven_features(gapp)
    test_output_is_byte_deterministic(gapp)
    test_flow_depends_on_resolved_pages(gapp)
    test_data_model_none_omits_feature(gapp)
    test_data_model_local_emits_feature(gapp)
    test_empty_permissions_omits_class(gapp)
    test_empty_acceptance_raises_pipeline_error(gapp)
    test_appspec_refs_are_resolvable_json_pointers(gapp)
    test_brief_lineage_points_to_feature_inventory_path(gapp)
    test_command_writes_file_and_prints_path(gapp)
    test_schema_file_exists_and_parses()
    test_cli_via_bin_gapp()
    print("PASS: gapp feature-inventory — derivation contract + schema + CLI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
