#!/usr/bin/env python3
"""Focused checks for iOS full-function acceptance report semantics."""

from __future__ import annotations

import importlib.util
import json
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


def sample_plan(main_dart_path: Path | None = None, review_asset_path: Path | None = None) -> dict:
    main_dart = str(main_dart_path) if main_dart_path else "lib/main.dart"
    review_asset = str(review_asset_path) if review_asset_path else "review_assets/manifest.json"
    return {
        "schema_version": "feature-acceptance-plan.v1",
        "source": "sample/feature_acceptance_plan.json",
        "functions": [
            {
                "function_id": "timer-primary-flow",
                "entry_point": "/",
                "action_steps": ["open_home", "observe_result"],
                "expected_evidence": [
                    {"type": "source_signal", "path": main_dart, "signals": ["Start"]},
                    {"type": "review_asset", "path": review_asset},
                ],
                "platforms": ["android", "ios"],
                "source_trace": {"appspec": [{"path": "appspec.yaml", "refs": ["flows"]}]},
                "reachability": {"status": "committed_reachable"},
            },
            {
                "function_id": "acceptance-1",
                "entry_point": "/",
                "action_steps": ["open_home"],
                "expected_evidence": [{"type": "source_signal", "path": main_dart, "signals": ["Reset"]}],
                "platforms": ["android", "ios"],
                "source_trace": {"appspec": [{"path": "appspec.yaml", "refs": ["acceptance[0]"]}]},
            },
        ],
    }


def main() -> int:
    gapp = load_gapp_module()

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        startup = {
            "verdict": "blocked",
            "runtime_startup_pass": False,
            "report_path": str(out / "ios_acceptance_report.json"),
            "blocker_code": "simctl_unavailable",
            "blocker_reason": "CoreSimulatorService unavailable",
            "simulator": {"status": "blocked"},
        }
        report = gapp.build_ios_feature_acceptance_report(plan=sample_plan(), output_dir=out, startup_acceptance=startup)
        assert report["schema_version"] == "ios-feature-acceptance-report.v1", report
        assert report["verdict"] == "blocked", report
        assert report["runtime_startup_pass"] is False, report
        assert report["plan_function_count"] == 2, report
        assert report["reported_function_count"] == 2, report
        assert report["committed_reachable_function_count"] == 2, report
        assert report["covered_function_ids"] == [], report
        assert report["untested_committed_functions"] == ["timer-primary-flow", "acceptance-1"], report
        for feature in report["features"]:
            assert feature["status"] == "blocked", feature
            assert feature["exercised"] is False, feature
            assert "simctl_unavailable" in feature["blocker_codes"], feature
            assert feature["source_trace"], feature
            assert feature["reachability"], feature
            assert feature["evidence"]["screenshot_present"] is False, feature

        json_path, md_path = gapp.write_ios_feature_acceptance_report(out, report)
        parsed = json.load(open(json_path, encoding="utf-8"))
        assert parsed["reported_function_count"] == 2, parsed
        assert Path(md_path).exists(), md_path

    normalized = gapp.normalize_plan_function(
        {"function_id": "generic-only", "action_steps": ["open_home"], "expected_evidence": [{"type": "source_signal"}]},
        1,
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        screenshot = out / "feature_evidence/generic-only/screenshot.png"
        screenshot.parent.mkdir(parents=True)
        screenshot.write_bytes(b"fake-png")
        original_run = gapp.subprocess.run
        try:
            class FakeProc:
                returncode = 0
                stdout = ""
                stderr = ""

            gapp.subprocess.run = lambda *args, **kwargs: FakeProc()
            feature = gapp.collect_ios_feature_journey(udid="SIM-1", output_dir=out, plan_function=normalized)
        finally:
            gapp.subprocess.run = original_run
        assert feature["exercised"] is False, feature
        assert feature["status"] == "fail", feature
        assert feature["blocker_codes"] == [], feature
        assert feature["evidence"]["probe"]["expected_evidence_pass"] is False, feature

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        main_dart = out / "generated/lib/main.dart"
        main_dart.parent.mkdir(parents=True)
        main_dart.write_text("Text('Start'); Text('Reset');", encoding="utf-8")
        review_manifest = out / "review_assets/manifest.json"
        review_manifest.parent.mkdir(parents=True)
        review_manifest.write_text("{}", encoding="utf-8")
        screenshot = out / "feature_evidence/timer-primary-flow/screenshot.png"
        screenshot.parent.mkdir(parents=True)
        screenshot.write_bytes(b"fake-png")
        acceptance_screenshot = out / "feature_evidence/acceptance-1/screenshot.png"
        acceptance_screenshot.parent.mkdir(parents=True)
        acceptance_screenshot.write_bytes(b"fake-png")
        startup = {
            "verdict": "pass",
            "runtime_startup_pass": True,
            "report_path": str(out / "ios_acceptance_report.json"),
            "simulator": {"status": "resolved", "udid": "SIM-1", "name": "iPhone"},
        }
        original_run = gapp.subprocess.run
        try:
            class FakeProc:
                returncode = 0
                stdout = ""
                stderr = ""

            gapp.subprocess.run = lambda *args, **kwargs: FakeProc()
            report = gapp.build_ios_feature_acceptance_report(
                plan=sample_plan(main_dart_path=main_dart, review_asset_path=review_manifest),
                output_dir=out,
                startup_acceptance=startup,
            )
        finally:
            gapp.subprocess.run = original_run
        assert report["verdict"] == "pass", report
        assert report["covered_function_ids"] == ["timer-primary-flow", "acceptance-1"], report
        assert report["untested_committed_functions"] == [], report
        assert all(feature["exercised"] for feature in report["features"]), report
        assert all(feature["evidence"]["probe"]["expected_evidence_pass"] for feature in report["features"]), report

    print("PASS: iOS feature acceptance report preserves blocked and evidence-gated semantics")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
