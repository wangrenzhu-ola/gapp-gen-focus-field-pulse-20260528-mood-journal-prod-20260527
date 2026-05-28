#!/usr/bin/env python3
"""Issue #115 UltraQA regressions for naked /gapp package parity gates."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_BIN = REPO_ROOT / "bin" / "gapp"
RUNTIME = REPO_ROOT / "skills" / "gapp" / "references" / "goal_mode_runtime.py"


def load_runtime_module() -> Any:
    spec = importlib.util.spec_from_file_location("goal_mode_runtime_issue115", RUNTIME)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_gapp_goal(tmp_path: Path, prompt: str, *extra: str) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    env = os.environ.copy()
    env["GAPP_SKIP_MOBILE_BUILDS"] = "1"
    result = subprocess.run(
        [
            str(GAPP_BIN),
            prompt,
            "--json",
            "--package-pool-root",
            str(tmp_path / "package-pool"),
            "--queue-root",
            str(tmp_path / "queue"),
            *extra,
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )
    assert result.returncode in {0, 2}, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    goal_dir = Path(payload["manifest_ref"]).parent
    manifest = json.loads((goal_dir / "manifest.json").read_text(encoding="utf-8"))
    return payload, goal_dir, manifest


def test_inventory_prompt_materializes_inventory_source_without_customer_visit_residue(tmp_path: Path):
    _payload, goal_dir, manifest = run_gapp_goal(
        tmp_path,
        "inventory expiry scan and shopping list app",
        "--no-auto-launch-worker",
    )

    final = manifest["final_lineage"]
    materialization = json.loads((goal_dir / final["generated_app_materialization_ref"]).read_text(encoding="utf-8"))
    source_inventory = json.loads((goal_dir / final["source_inventory_ref"]).read_text(encoding="utf-8"))

    assert materialization["materialization_domain"] == "inventory", materialization
    modules = {item["module_id"] for item in source_inventory["feature_modules"]}
    assert {
        "inventory_dashboard",
        "expiry_tracking",
        "barcode_scan_intake",
        "shopping_list_replenishment",
        "stock_export_privacy",
    }.issubset(modules), source_inventory

    paths = {item["path"] for item in source_inventory["files"]}
    assert "generated_app/lib/models/inventory_item.dart" in paths
    assert "generated_app/lib/pages/shopping_list_page.dart" in paths
    stale_terms = ("customer", "visit", "follow_up", "follow-up", "Customer", "Visit")
    assert not any(any(term in path for term in stale_terms) for path in paths), sorted(paths)

    source_text = "\n".join(
        (goal_dir / item["path"]).read_text(encoding="utf-8")
        for item in source_inventory["files"]
        if item["path"].endswith((".dart", ".md"))
    )
    assert "InventoryItem" in source_text
    assert "ShoppingList" in source_text
    assert "CustomerRepository" not in source_text
    assert "VisitRecord" not in source_text

    creative = json.loads((goal_dir / "creative_stage" / "creative_brief.json").read_text(encoding="utf-8"))
    assert creative["selected_direction"] == "modular inventory expiry and replenishment workflow", creative
    router = json.loads((goal_dir / "router_readback.json").read_text(encoding="utf-8"))
    assert "follow_up" not in router, router
    assert "package_quality_readback" in router, router
    artifact_text = "\n".join(
        p.read_text(encoding="utf-8")
        for rel in [
            "creative_stage/creative_brief.json",
            "stories/story-9505/story.json",
            "gcw/story-9505/plan.json",
            "router_readback.json",
        ]
        for p in [goal_dir / rel]
    )
    assert "modular customer visit workflow" not in artifact_text
    assert "Materialize follow-up behavior separately from capture" not in artifact_text

    gapp_manifest = json.loads((goal_dir / "gapp_manifest.json").read_text(encoding="utf-8"))
    artifact_evidence = gapp_manifest["artifact_evidence"]
    assert artifact_evidence["metadata"], gapp_manifest
    assert artifact_evidence["safety"], gapp_manifest
    for ref in [*artifact_evidence["metadata"], *artifact_evidence["safety"]]:
        assert (goal_dir / ref).exists(), ref


def test_sleep_prompt_materializes_wellness_domain_and_package_profile(tmp_path: Path):
    _payload, goal_dir, manifest = run_gapp_goal(
        tmp_path,
        "meditation breathing and sleep journal app",
        "--no-auto-launch-worker",
    )

    final = manifest["final_lineage"]
    materialization = json.loads((goal_dir / final["generated_app_materialization_ref"]).read_text(encoding="utf-8"))
    source_inventory = json.loads((goal_dir / final["source_inventory_ref"]).read_text(encoding="utf-8"))
    creative = json.loads((goal_dir / "creative_stage" / "creative_brief.json").read_text(encoding="utf-8"))
    package_profile = json.loads((goal_dir / final["package_profile_ref"]).read_text(encoding="utf-8"))

    assert materialization["materialization_domain"] == "wellness_sleep", materialization
    assert package_profile["materialization_domain"] == "wellness_sleep", package_profile
    assert final["package_profile_ref"] == "package_profile.json", final
    assert "modular meditation, breathing, and sleep journal workflow" == creative["selected_direction"], creative
    modules = {item["module_id"] for item in source_inventory["feature_modules"]}
    assert {"session_dashboard", "breathing_timer", "sleep_journal", "habit_streaks", "privacy_export"}.issubset(modules), source_inventory
    artifact_text = "\n".join(
        p.read_text(encoding="utf-8")
        for rel in [
            "creative_stage/creative_brief.json",
            "package_profile.json",
            "generated_app/source_inventory.json",
            "generated_app/docs/product_readback.md",
        ]
        for p in [goal_dir / rel]
    )
    assert "modular customer visit workflow" not in artifact_text
    assert "CustomerRepository" not in artifact_text
    assert "VisitRecord" not in artifact_text

def test_rendered_previews_do_not_satisfy_runtime_screenshot_evidence(tmp_path: Path):
    _payload, goal_dir, manifest = run_gapp_goal(
        tmp_path,
        "inventory expiry scan and shopping list app",
        "--no-auto-launch-worker",
    )

    final = manifest["final_lineage"]
    screenshots = json.loads((goal_dir / final["screenshot_inventory_ref"]).read_text(encoding="utf-8"))
    verdict = json.loads((goal_dir / final["package_quality_verdict_ref"]).read_text(encoding="utf-8"))
    comparison = json.loads((goal_dir / final["autobya_comparison_report_ref"]).read_text(encoding="utf-8"))
    prototype = json.loads((goal_dir / "prototype_design" / "prototype_manifest.json").read_text(encoding="utf-8"))

    assert screenshots["rendered_preview_verified"] is True, screenshots
    assert screenshots["runtime_verified"] is False, screenshots
    assert prototype["provider"] == "app_factory_rendered_preview", prototype
    assert prototype["rendered_preview_verified"] is True, prototype
    assert prototype["runtime_verified"] is False, prototype
    assert verdict["screenshots"]["runtime_screenshot_count"] == 0, verdict
    assert "runtime_screenshot_evidence_missing" in {item["code"] for item in verdict["mobile_release_blocked_checks"]}, verdict
    comparison_md = (goal_dir / final["autobya_comparison_report_md_ref"]).read_text(encoding="utf-8")
    assert comparison["evidence_status"]["screenshots_runtime_evidence"] == "partial", comparison
    assert comparison["comparison"]["screenshots_runtime_evidence"] == "partial", comparison
    assert comparison["verdict"] != "PASS", comparison
    assert f"- Verdict: {comparison['verdict']}" in comparison_md


def test_rendered_preview_capture_type_overrides_runtime_verified_drift(tmp_path: Path):
    _payload, goal_dir, manifest = run_gapp_goal(
        tmp_path,
        "inventory expiry scan and shopping list app",
        "--no-auto-launch-worker",
    )

    runtime = load_runtime_module()
    app_evidence = manifest["generated_app"]
    screenshot_ref = app_evidence["screenshot_inventory_ref"]
    screenshots = json.loads((goal_dir / screenshot_ref).read_text(encoding="utf-8"))
    for item in screenshots["screenshots"]:
        item["capture_type"] = "rendered_preview"
        item["device_runtime"] = "simulator"
        item["runtime_verified"] = True
    screenshots["runtime_verified"] = True
    runtime.write_json(goal_dir / screenshot_ref, screenshots)

    final_refs = runtime._write_app_factory_final_artifacts(goal_dir, manifest, app_evidence)
    verdict = json.loads((goal_dir / final_refs["package_quality_verdict_ref"]).read_text(encoding="utf-8"))
    comparison = json.loads((goal_dir / final_refs["autobya_comparison_report_ref"]).read_text(encoding="utf-8"))

    assert verdict["screenshots"]["runtime_screenshot_count"] == 0, verdict
    assert "runtime_screenshot_evidence_missing" in {item["code"] for item in verdict["mobile_release_blocked_checks"]}, verdict
    assert comparison["evidence_counts"]["runtime_screenshots"] == 0, comparison
    assert comparison["evidence_status"]["screenshots_runtime_evidence"] == "partial", comparison


def test_autobya_comparison_blocks_when_package_quality_blocks_story_evidence(tmp_path: Path):
    _payload, goal_dir, manifest = run_gapp_goal(
        tmp_path,
        "a field visit follow-up app",
        "--no-auto-launch-worker",
    )

    runtime = load_runtime_module()
    app_evidence = manifest["generated_app"]
    android_artifact = goal_dir / "generated_app/build/app/outputs/flutter-apk/app-release.apk"
    ios_artifact = goal_dir / "generated_app/build/ios/iphonesimulator/Runner.app"
    android_artifact.parent.mkdir(parents=True, exist_ok=True)
    android_artifact.write_bytes(b"synthetic apk evidence")
    ios_artifact.mkdir(parents=True, exist_ok=True)
    (ios_artifact / "Info.plist").write_text("synthetic ios evidence", encoding="utf-8")
    for lane, artifact in {"android": android_artifact, "ios": ios_artifact}.items():
        status = app_evidence["test_evidence"]["mobile_lanes"][lane]
        status.update({"status": "pass", "error": None, **runtime._artifact_metadata(goal_dir, artifact)})
        runtime.write_json(goal_dir / status["status_ref"], status)

    screenshots = json.loads((goal_dir / app_evidence["screenshot_inventory_ref"]).read_text(encoding="utf-8"))
    for item in screenshots["screenshots"]:
        item["capture_type"] = "ios_simulator"
        item["device_runtime"] = "simulator"
        item["runtime_verified"] = True
    screenshots["runtime_verified"] = True
    runtime.write_json(goal_dir / app_evidence["screenshot_inventory_ref"], screenshots)

    final_refs = runtime._write_app_factory_final_artifacts(goal_dir, manifest, app_evidence)
    verdict = json.loads((goal_dir / final_refs["package_quality_verdict_ref"]).read_text(encoding="utf-8"))
    comparison = json.loads((goal_dir / final_refs["autobya_comparison_report_ref"]).read_text(encoding="utf-8"))

    assert verdict["verdict"] == "BLOCK", verdict
    assert verdict["story_execution_blocked_checks"], verdict
    assert comparison["package_quality_gate"]["verdict"] == "BLOCK", comparison
    assert comparison["story_evidence_gate"]["blocked_checks"], comparison
    assert comparison["verdict"] != "PASS", comparison


def test_canonical_chain_reports_blocked_refs_as_blocked_not_missing(tmp_path: Path):
    _payload, goal_dir, manifest = run_gapp_goal(
        tmp_path,
        "a field visit follow-up app",
        "--no-auto-launch-worker",
    )

    chain = json.loads((goal_dir / "canonical_production_chain.json").read_text(encoding="utf-8"))
    codes = {item["code"] for item in chain["blockers"]}
    assert "canonical_acceptance_blocked" in codes, chain
    assert "canonical_package_quality_blocked" in codes, chain
    assert "missing_canonical_acceptance" not in codes, chain
    assert "missing_canonical_package_quality" not in codes, chain


def test_sync_worker_accepts_json_flag(tmp_path: Path):
    payload, _goal_dir, _manifest = run_gapp_goal(
        tmp_path,
        "inventory expiry scan and shopping list app",
    )
    result = subprocess.run(
        [
            str(GAPP_BIN),
            "queue",
            "sync-worker",
            "--json",
            "--queue-root",
            str(tmp_path / "queue"),
            payload["job_id"],
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "GAPP_SKIP_MOBILE_BUILDS": "1"},
    )
    assert result.returncode in {0, 2}, result.stderr + result.stdout
    synced = json.loads(result.stdout)
    assert synced["schema_version"] == "gapp-worker-sync-result.v1", synced
