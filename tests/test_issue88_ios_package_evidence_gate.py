#!/usr/bin/env python3
"""Regression tests for Issue #88 iOS simulator package evidence gate."""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PATH = REPO_ROOT / "skills" / "package-profile-runtime" / "package_profile_runtime.py"


def load_module():
    spec = importlib.util.spec_from_file_location("package_profile_runtime", RUNTIME_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def screenshot_refs():
    return [
        {"role": "dashboard", "sha256": "a" * 64, "dimensions": [1206, 2622], "source": "xcrun simctl io screenshot"},
        {"role": "agenda", "sha256": "b" * 64, "dimensions": [1206, 2622], "source": "xcrun simctl io screenshot"},
        {"role": "packing", "sha256": "c" * 64, "dimensions": [1206, 2622], "source": "xcrun simctl io screenshot"},
        {"role": "expenses", "sha256": "d" * 64, "dimensions": [1206, 2622], "source": "xcrun simctl io screenshot"},
    ]


def valid_review_assets():
    return {
        "store_listing": "WorkTrip Companion manages trip agenda, packing checklist, and expense summary.",
        "icon_spec": "A travel command center icon with route and briefcase motif.",
        "screenshot_bindings": [
            {"role": shot["role"], "sha256": shot["sha256"], "source_widget": f"{shot['role'].title()}Screen"}
            for shot in screenshot_refs()
        ],
    }


def valid_manifest(module):
    profile = module.normalize_ios_simulator_package_profile(
        {
            "name": "WorkTrip Companion",
            "bundleId": "com.jufeng.preview.worktripCompanion",
            "category": "travel",
        }
    )
    profile["domain_terms"] = ["worktrip", "trip", "agenda", "packing", "expense"]
    return {
        "package_profile": profile,
        "evidence_pack": {"screenshots": screenshot_refs(), "review_assets": valid_review_assets()},
        "delivery_manifest": {"status": "pass", "verification": ["simulator preview pass"]},
        "upstream_status": "pass",
    }


def blocker_codes(gate):
    return {item["code"] for item in gate["blockers"]}


def test_normalizer_removes_raw_prompt_and_sets_simulator_lane():
    module = load_module()
    raw = {
        "name": "生成一个 iOS 本地优先的出差行程助手 WorkTrip Companion，帮助业务出差者管理行程仪表盘、日程详情、行李清单、费用摘要四个核心功能",
        "bundleId": "com.example.生成一个ios本地优先的出差行程助手worktripcompanion帮",
        "category": "travel",
    }
    normalized = module.normalize_ios_simulator_package_profile(raw)
    assert normalized["display_name"] == "WorkTrip Companion"
    assert normalized["lane"] == "unsigned_simulator_preview"
    assert normalized["bundle_id"] == "com.jufeng.preview.workTripCompanion"
    assert "APK" not in " ".join(normalized["acceptance"])
    assert not module.contains_raw_prompt_leak(normalized)


def test_stale_pomodoro_review_assets_fail_worktrip_gate():
    module = load_module()
    manifest = valid_manifest(module)
    manifest["evidence_pack"]["review_assets"] = {
        "store_listing": "Simple Pomodoro focus timer for Android and Google Play.",
        "icon_spec": "Tomato-clock timer icon.",
        "screenshot_bindings": valid_review_assets()["screenshot_bindings"],
    }
    gate = module.evaluate_package_run_manifest(manifest)
    assert gate["status"] == "blocked"
    assert "stale_review_asset_domain" in blocker_codes(gate)


def test_ios_profile_with_apk_acceptance_fails():
    module = load_module()
    manifest = valid_manifest(module)
    manifest["package_profile"]["acceptance"].append("APK opens to home screen")
    gate = module.evaluate_package_run_manifest(manifest)
    assert gate["status"] == "blocked"
    assert "ios_acceptance_mentions_apk_or_android" in blocker_codes(gate)


def test_raw_prompt_identity_fails():
    module = load_module()
    manifest = valid_manifest(module)
    manifest["package_profile"]["display_name"] = "生成一个 iOS 本地优先的出差行程助手 WorkTrip Companion"
    gate = module.evaluate_package_run_manifest(manifest)
    assert gate["status"] == "blocked"
    assert "raw_prompt_leak" in blocker_codes(gate)


def test_valid_unsigned_simulator_preview_package_passes():
    module = load_module()
    gate = module.evaluate_package_run_manifest(valid_manifest(module))
    assert gate["status"] == "pass"
    assert gate["blocker_count"] == 0


if __name__ == "__main__":
    test_normalizer_removes_raw_prompt_and_sets_simulator_lane()
    test_stale_pomodoro_review_assets_fail_worktrip_gate()
    test_ios_profile_with_apk_acceptance_fails()
    test_raw_prompt_identity_fails()
    test_valid_unsigned_simulator_preview_package_passes()
    print("PASS: issue88 iOS package evidence gate tests")
