#!/usr/bin/env python3
"""Story #223 automatic package gate checks for /gapp Goal Mode lessons."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills/flutter-app-generator/gapp.py"
ACCEPTANCE_PATH = REPO_ROOT / "skills/flutter-blackbox-acceptance/acceptance.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_prompt_leak_and_generic_template_ui_are_rework_failures():
    acceptance = load_module("acceptance_story223", ACCEPTANCE_PATH)

    prompt_leak = acceptance.visual_semantic_verdict(
        runtime_startup_pass=True,
        consistency={"all_pass": True},
        first_screen={"screenshot_present": True, "screenshot_path": "first_screen.png", "app_in_foreground": True},
        source_text="Text('System prompt: build a focus timer');",
    )
    assert prompt_leak["verdict"] == "fail"
    assert "no_prompt_leak" in prompt_leak["failed_checks"]

    generic = acceptance.visual_semantic_verdict(
        runtime_startup_pass=True,
        consistency={"all_pass": True},
        first_screen={"screenshot_present": True, "screenshot_path": "first_screen.png", "app_in_foreground": True},
        source_text="TextField(decoration: InputDecoration(hintText: 'Enter value')); ElevatedButton(onPressed: () {}, child: Text('Process'));",
    )
    assert generic["verdict"] == "fail"
    assert "not_generic_template_ui" in generic["failed_checks"]


def test_repaired_domain_ui_sample_passes_visual_semantic_gate():
    acceptance = load_module("acceptance_story223_pass", ACCEPTANCE_PATH)
    verdict = acceptance.visual_semantic_verdict(
        runtime_startup_pass=True,
        consistency={"all_pass": True},
        first_screen={"screenshot_present": True, "screenshot_path": "first_screen.png", "app_in_foreground": True},
        source_text="""
class FieldAuditHome extends StatelessWidget {
  Widget build(context) => Column(children: [
    Text('Site Audit Log'), Text('Capture snag notes'),
    FilledButton(onPressed: _addFinding, child: Text('Add finding')),
    NavigationBar(destinations: [NavigationDestination(icon: Icon(Icons.list), label: 'Findings')])
  ]);
}
void _addFinding() {}
""",
    )
    assert verdict["verdict"] == "pass", verdict


def _write_json(path: Path, data: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _ready_metadata() -> dict:
    return {
        "verdict": "ready",
        "rows": [
            {"field": "privacy_policy_url", "reviewer_status": "ready"},
            {"field": "user_agreement_url", "reviewer_status": "ready"},
            {"field": "support_url", "reviewer_status": "ready"},
        ],
        "blockers": [],
    }


def _write_test_png(path: Path, width: int = 390, height: int = 844) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + (13).to_bytes(4, "big")
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x02\x00\x00\x00"
        + b"\x00\x00\x00\x00"
    )


def _ready_asset_file_manifest(base: Path) -> dict:
    def write_asset(rel_path: str, role: str, source: str, width: int = 390, height: int = 844) -> dict:
        file_path = base / rel_path
        _write_test_png(file_path, width, height)
        content = file_path.read_bytes()
        return {
            "path": rel_path,
            "sha256": hashlib.sha256(content).hexdigest(),
            "size": len(content),
            "dimensions": {"width": width, "height": height},
            "source": source,
            "role": role,
        }

    return {
        "verdict": "ready",
        "counts": {"icon": 1, "launch_image": 1, "runtime_store_screenshot": 4},
        "assets": [
            write_asset("icon.png", "icon", "generated_flutter_project", 1024, 1024),
            write_asset("launch.png", "launch_image", "generated_flutter_project", 1024, 1024),
            *[write_asset(f"screenshots/{idx:02d}.png", "runtime_store_screenshot", "runtime_capture") for idx in range(1, 5)],
        ],
        "blockers": [],
    }


def test_missing_real_assets_and_missing_ios_lane_block_package_gate(tmp_path: Path):
    gapp = load_module("gapp_story223", GAPP_PATH)
    metadata = _write_json(tmp_path / "metadata_bundle.json", _ready_metadata())
    material = _write_json(tmp_path / "material_pack_precheck.json", {
        "verdict": "blocked",
        "items": [{"item": "screenshots", "required": True, "status": "generated_spec_only"}],
        "blockers": ["Actual device screenshots not generated in P3."],
    })
    consistency = _write_json(tmp_path / "consistency_risks.json", {"verdict": "clear", "risks": []})
    android_features = _write_json(tmp_path / "android_feature_acceptance_report.json", {"verdict": "pass"})
    manifest = {
        "platform": "android",
        "steps": {"acceptance": {"verdict": "pass", "visual_semantic_verdict": {"verdict": "pass", "failed_checks": []}}},
        "artifacts": {
            "metadata_bundle": metadata,
            "material_pack_precheck": material,
            "consistency_risks": consistency,
            "android_feature_acceptance_report": android_features,
        },
        "production_bundle": {},
    }
    gates = gapp.evaluate_story223_package_gates(argparse.Namespace(platform="android"), manifest)
    assert gates["verdict"] == "blocked", gates
    assert "review_asset_gate" in gates["failed_gates"], gates
    assert gates["review_asset_gate"]["status"] == "blocked", gates
    assert "ios_lane_gate" in gates["failed_gates"], gates
    assert gates["ios_lane_gate"]["blocker_code"] == "ios_lane_missing", gates


def test_real_assets_and_truthful_ios_blocker_produce_partial_blocked_evidence(tmp_path: Path):
    gapp = load_module("gapp_story223_partial", GAPP_PATH)
    metadata = _write_json(tmp_path / "metadata_bundle.json", _ready_metadata())
    material = _write_json(tmp_path / "material_pack_precheck.json", {
        "verdict": "ready",
        "items": [{"item": "screenshots", "required": True, "status": "present", "evidence_ref": "review_assets/screenshots/01.png"}],
        "blockers": [],
    })
    consistency = _write_json(tmp_path / "consistency_risks.json", {"verdict": "clear", "risks": []})
    asset_file_manifest = _write_json(tmp_path / "asset_file_manifest.json", _ready_asset_file_manifest(tmp_path))
    android_features = _write_json(tmp_path / "android_feature_acceptance_report.json", {"verdict": "pass"})
    manifest = {
        "platform": "both",
        "steps": {
            "acceptance": {"verdict": "pass", "visual_semantic_verdict": {"verdict": "pass", "failed_checks": []}},
            "ios_feature_acceptance": {"verdict": "blocked", "status": "blocked", "blocker_code": "simctl_unavailable"},
        },
        "artifacts": {
            "metadata_bundle": metadata,
            "material_pack_precheck": material,
            "consistency_risks": consistency,
            "asset_file_manifest": asset_file_manifest,
            "android_feature_acceptance_report": android_features,
        },
        "production_bundle": {"apk": {"path": "apk/app-release.apk", "sha256": "abc", "size_bytes": 123, "source": "flutter build"}},
    }
    gates = gapp.evaluate_story223_package_gates(argparse.Namespace(platform="both"), manifest)
    assert gates["verdict"] == "blocked", gates
    assert gates["review_asset_gate"]["status"] == "pass", gates
    assert gates["acceptance_gate"]["status"] == "blocked", gates
    assert "ios_acceptance:missing" in gates["acceptance_gate"]["blockers"], gates
    assert gates["ios_lane_gate"]["status"] == "blocked", gates
    assert gates["package_evidence_refs"]["apk"]["sha256"] == "abc", gates


def test_story223_gates_are_advisory_unless_explicitly_enforced(tmp_path: Path):
    gapp = load_module("gapp_story223_enforcement", GAPP_PATH)
    metadata = _write_json(tmp_path / "metadata_bundle.json", _ready_metadata())
    material = _write_json(tmp_path / "material_pack_precheck.json", {
        "verdict": "blocked",
        "items": [{"item": "screenshots", "required": True, "status": "generated_spec_only"}],
        "blockers": ["Actual device screenshots not generated in P3."],
    })
    consistency = _write_json(tmp_path / "consistency_risks.json", {"verdict": "clear", "risks": []})
    manifest = {
        "status": "pass",
        "platform": "android",
        "steps": {},
        "artifacts": {
            "metadata_bundle": metadata,
            "material_pack_precheck": material,
            "consistency_risks": consistency,
        },
        "production_bundle": {},
    }
    paths = {
        "story223_package_gates": tmp_path / "story223_package_gates.json",
        "package_quality_verdict": tmp_path / "package_quality_verdict.json",
    }

    advisory = gapp.apply_story223_package_gates(argparse.Namespace(platform="android", enforce_package_readiness_gates=False), manifest, paths)
    assert advisory["verdict"] == "blocked", advisory
    assert advisory["enforcement"] == "advisory", advisory
    assert manifest["status"] == "pass", manifest
    assert manifest["steps"]["story223_package_gates"]["status"] == "advisory_blocked", manifest
    assert manifest["steps"]["story223_package_gates"]["blocking"] is False, manifest

    default_blocking_manifest = {
        "status": "pass",
        "platform": "android",
        "steps": {},
        "artifacts": manifest["artifacts"],
        "production_bundle": {},
    }
    default_blocking = gapp.apply_story223_package_gates(
        argparse.Namespace(platform="android"),
        default_blocking_manifest,
        paths,
    )
    assert default_blocking["enforcement"] == "blocking", default_blocking
    assert default_blocking_manifest["status"] == "blocked", default_blocking_manifest
    assert default_blocking_manifest["steps"]["story223_package_gates"]["status"] == "blocked", default_blocking_manifest
    assert default_blocking_manifest["steps"]["package_quality_verdict"]["status"] == "blocked", default_blocking_manifest
    assert default_blocking_manifest["artifacts"]["package_quality_verdict"] == str(paths["package_quality_verdict"]), default_blocking_manifest
    package_verdict = json.loads(paths["package_quality_verdict"].read_text(encoding="utf-8"))
    assert package_verdict["verdict"] == "blocked", package_verdict
    assert "package_profile" in package_verdict["blocked_checks"], package_verdict
    assert "evidence_pack_learning_loop" in package_verdict["blocked_checks"], package_verdict
    assert "Visual semantic pass" in package_verdict["claim_boundary"], package_verdict
    assert default_blocking_manifest["production_bundle"]["package_quality_verdict"]["exists"] is True, default_blocking_manifest

    blocking_manifest = {
        "status": "pass",
        "platform": "android",
        "steps": {},
        "artifacts": manifest["artifacts"],
        "production_bundle": {},
    }
    blocking = gapp.apply_story223_package_gates(
        argparse.Namespace(platform="android", enforce_package_readiness_gates=True),
        blocking_manifest,
        paths,
    )
    assert blocking["enforcement"] == "blocking", blocking
    assert blocking_manifest["status"] == "blocked", blocking_manifest
    assert blocking_manifest["steps"]["story223_package_gates"]["status"] == "blocked", blocking_manifest
