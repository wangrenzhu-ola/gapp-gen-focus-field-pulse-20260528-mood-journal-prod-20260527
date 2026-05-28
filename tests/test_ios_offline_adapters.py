#!/usr/bin/env python3
"""Smoke tests for Story #49 iOS offline adapters."""

from __future__ import annotations

import importlib.util
import json
import plistlib
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
ADAPTER_PATH = REPO_ROOT / "skills" / "ios-offline-adapters" / "ios_offline_adapters.py"


def load_module():
    spec = importlib.util.spec_from_file_location("ios_offline_adapters", ADAPTER_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_project(root: Path) -> dict[str, Path]:
    project = root / "project"
    ios = project / "ios" / "Runner"
    xcode = project / "ios" / "Runner.xcodeproj"
    ios.mkdir(parents=True)
    xcode.mkdir(parents=True)
    (project / "pubspec.yaml").write_text("name: sample_app\nversion: 0.1.0+7\n", encoding="utf-8")
    with (ios / "Info.plist").open("wb") as f:
        plistlib.dump({"CFBundleIdentifier": "com.example.sample"}, f)
    (xcode / "project.pbxproj").write_text("// !$*UTF8*$!\nIPHONEOS_DEPLOYMENT_TARGET = 12.0;\nTARGETED_DEVICE_FAMILY = 1,2;\n", encoding="utf-8")
    icon = root / "icon.png"
    launch = root / "launch.png"
    storekit = root / "products.storekit"
    icon.write_bytes(b"\x89PNG\r\n\x1a\nicon")
    launch.write_bytes(b"\x89PNG\r\n\x1a\nlaunch")
    with storekit.open("wb") as f:
        plistlib.dump({"products": [{"id": "com.example.iap.basic"}, {"id": "com.example.iap.pro"}]}, f)
    return {"project": project, "icon": icon, "launch": launch, "storekit": storekit}


def test_ios_offline_adapters_emit_before_after_readback_and_sensitive_boundary():
    module = load_module()
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        paths = make_project(root)
        args = type(
            "Args",
            (),
            {
                "project_dir": str(paths["project"]),
                "evidence_dir": str(root / "evidence"),
                "app_version": "2.3.4",
                "build_number": "19",
                "deployment_target": "13.0",
                "orientation": "portrait",
                "device_family": "iphone",
                "icon_source": str(paths["icon"]),
                "launch_source": str(paths["launch"]),
                "storekit_source": str(paths["storekit"]),
            },
        )()
        report = module.run_adapters(args)
        assert report["status"] == "pass"
        assert Path(report["evidence_path"]).exists()
        by_id = {item["id"]: item for item in report["adapters"]}
        for adapter_id in ["podfile_workspace", "version_deployment", "orientation_device_family", "asset_catalog", "storekit_offline_contract"]:
            assert by_id[adapter_id]["status"] == "pass"
            assert by_id[adapter_id]["before"]
            assert by_id[adapter_id]["after"]
            assert by_id[adapter_id]["readback"]
        assert by_id["podfile_workspace"]["readback"]["podfile_contains_flutter_setup"] is True
        assert by_id["version_deployment"]["readback"]["observed"]["CFBundleShortVersionString"] == "2.3.4"
        assert by_id["version_deployment"]["readback"]["observed"]["CFBundleVersion"] == "19"
        assert by_id["version_deployment"]["readback"]["observed"]["MinimumOSVersion"] == "13.0"
        assert by_id["orientation_device_family"]["readback"]["observed"]["UISupportedInterfaceOrientations"] == ["UIInterfaceOrientationPortrait"]
        assert by_id["orientation_device_family"]["readback"]["observed"]["UIDeviceFamily"] == [1]
        copied = by_id["asset_catalog"]["readback"]["copied_assets"]
        assert copied["icon"]["sha256"]
        assert copied["launch_image"]["sha256"]
        storekit = by_id["storekit_offline_contract"]["readback"]
        assert storekit["storekit_sha256"]
        assert storekit["product_count"] == 2
        assert storekit["scheme_policy"]["debug_scheme_present"] is True
        assert storekit["scheme_policy"]["debug_storekit_present"] is True
        assert storekit["scheme_policy"]["release_profile_storekit_absent"] is True
        assert "no real purchase" in storekit["sensitive_boundary"]
        manual = by_id["manual_sensitive_blocker_boundary"]["manual_sensitive_blockers"]
        assert {item["code"] for item in manual} >= {"apple_developer_certificate", "provisioning_profile", "app_store_connect", "mfa_or_human_verification", "payment_or_real_purchase", "code_signing_identity"}
        serialized = json.dumps(report)
        assert "automation\": \"forbidden" in serialized


if __name__ == "__main__":
    test_ios_offline_adapters_emit_before_after_readback_and_sensitive_boundary()
    print("PASS: iOS offline adapters tests")
