#!/usr/bin/env python3
"""Focused checks for gapp final status mapping."""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills/flutter-app-generator/gapp.py"


def load_gapp_module():
    spec = importlib.util.spec_from_file_location("gapp_module", GAPP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def args(*, acceptance: bool, platform: str = "android") -> argparse.Namespace:
    return argparse.Namespace(acceptance=acceptance, platform=platform)


def main() -> int:
    gapp = load_gapp_module()
    parser = gapp.build_parser()
    help_text = parser.format_help()
    assert "巨风灵光" in help_text, help_text
    assert "legacy/engineering alias" in help_text, help_text
    assert parser.prog == "gapp", parser.prog
    gen_parser = parser._subparsers._group_actions[0].choices["generate"]
    defaults = gen_parser.parse_args(["A simple daily focus timer app"])
    assert defaults.build_mode == "release", defaults
    assert defaults.target_platform == "android-arm64", defaults
    assert defaults.enforce_package_readiness_gates is True, defaults
    advisory_defaults = gen_parser.parse_args(["A simple daily focus timer app", "--advisory-package-readiness-gates"])
    assert advisory_defaults.enforce_package_readiness_gates is False, advisory_defaults

    for wrapper in [REPO_ROOT / "bin/gapp", REPO_ROOT / "gapp"]:
        result = subprocess.run(
            [str(wrapper), "--help"],
            cwd=REPO_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, (wrapper, result.returncode, result.stderr)
        wrapper_help = result.stdout + result.stderr
        assert "usage: gapp" in wrapper_help, (wrapper, wrapper_help)
        assert "巨风灵光" in wrapper_help, (wrapper, wrapper_help)
        assert "legacy/engineering alias" in wrapper_help, (wrapper, wrapper_help)

    cases = [
        (False, {}, "pass"),
        (True, {"verdict": "pass"}, "pass"),
        (True, {"verdict": "blocked"}, "blocked"),
        (True, {"verdict": "fail"}, "fail"),
        (True, {"verdict": "missing_report"}, "fail"),
        (True, {}, "fail"),
    ]
    for acceptance, acceptance_step, expected in cases:
        manifest = {"steps": {"acceptance": acceptance_step}}
        actual = gapp.final_manifest_status(args(acceptance=acceptance), manifest)
        assert actual == expected, (acceptance, acceptance_step, actual, expected)

    ios_cases = [
        ({"verdict": "pass"}, "fail"),
        ({"verdict": "blocked"}, "fail"),
        ({"verdict": "fail"}, "fail"),
        ({}, "fail"),
    ]
    for ios_feature_step, expected in ios_cases:
        manifest = {"steps": {"ios_feature_acceptance": ios_feature_step}}
        actual = gapp.final_manifest_status(args(acceptance=True, platform="ios"), manifest)
        assert actual == expected, (ios_feature_step, actual, expected)

    both_manifest = {
        "steps": {
            "acceptance": {"verdict": "pass"},
            "ios_feature_acceptance": {"verdict": "pass"},
        }
    }
    assert gapp.final_manifest_status(args(acceptance=True, platform="both"), both_manifest) == "fail"
    both_manifest["steps"]["ios_acceptance"] = {"verdict": "blocked"}
    assert gapp.final_manifest_status(args(acceptance=True, platform="both"), both_manifest) == "blocked"

    reroute_cases = [
        (False, {}, "not_requested", False),
        (True, {"verdict": "pass"}, "delivered", False),
        (
            True,
            {
                "verdict": "fail",
                "visual_semantic_verdict": {"failed_checks": ["not_default_flutter_counter_app"]},
            },
            "automatic_rework",
            True,
        ),
        (True, {"verdict": "blocked", "blocker": "adb not found"}, "bug_loop", True),
        (True, {"verdict": "missing_report"}, "bug_loop", True),
    ]
    for acceptance, acceptance_step, expected_route, expected_required in reroute_cases:
        manifest = {"steps": {"acceptance": acceptance_step}}
        route = gapp.acceptance_reroute(args(acceptance=acceptance), manifest)
        assert route["route"] == expected_route, route
        assert route["required"] is expected_required, route
        assert route["rerun_plan"]["schema_version"] == "gapp-targeted-rerun-plan.v1", route
        assert route["rerun_plan"]["required"] is expected_required, route

    manifest = {
        "steps": {
            "acceptance": {
                "verdict": "fail",
                "visual_semantic_verdict": {"failed_checks": ["not_default_flutter_counter_app"]},
            }
        }
    }
    route = gapp.persist_acceptance_reroute(args(acceptance=True), manifest)
    assert route["route"] == "automatic_rework", route
    assert route["rerun_plan"]["safe_to_target"] is True, route
    assert "visual_semantic_acceptance" in route["rerun_plan"]["impacted_gates"], route
    assert manifest["acceptance_reroute"]["route"] == "automatic_rework", manifest
    assert manifest["status"] == "fail", manifest

    rework_doc = gapp.build_rework_records(manifest)
    assert len(rework_doc["typed_failure_classes"]) >= 3, rework_doc
    assert any(record["failure_class"] == "visual_qa_failure" for record in rework_doc["records"]), rework_doc

    source = GAPP_PATH.read_text(encoding="utf-8")
    persist_index = source.index("persist_acceptance_reroute(args, manifest)")
    raise_index = source.index("if result.returncode != 0 and not args.allow_blocked_acceptance:")
    assert persist_index < raise_index, "acceptance_reroute must be persisted before P5 failure raises"

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        apk = root / "app-release.apk"
        apk.write_bytes(b"fake release apk")
        metadata = root / "build_metadata.json"
        build_meta = {
            "build_mode": "release",
            "target_platform": "android-arm64",
            "apk_path": str(apk),
            "status": "success",
        }
        metadata.write_text(json.dumps(build_meta), encoding="utf-8")
        slim_ref = gapp.create_slim_delivery_pack(output_root=root, apk_path=apk, build_meta_path=metadata, build_meta=build_meta)
        assert slim_ref["exists"] is True, slim_ref
        assert slim_ref["artifact_type"] == "slim_final_delivery_pack", slim_ref
        assert slim_ref["build_mode"] == "release", slim_ref
        assert slim_ref["target_platform"] == "android-arm64", slim_ref
        assert gapp.delivery_policy(build_meta)["final_delivery_artifact"] is True
        with zipfile.ZipFile(slim_ref["path"]) as zf:
            names = zf.namelist()
        assert names == ["android/app-release.apk", "metadata/build_metadata.json", "delivery_manifest.json"], names
        assert not any(part in name for name in names for part in ["build/", ".dart_tool/", "cache/", "intermediates/", "duplicate_apk"]), names

    print("PASS: final manifest status follows requested P5 acceptance verdict")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
