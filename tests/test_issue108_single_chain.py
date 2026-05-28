#!/usr/bin/env python3
"""Issue #108 regressions for one canonical App production chain."""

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
    spec = importlib.util.spec_from_file_location("goal_mode_runtime_issue108", RUNTIME)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_goal(tmp_path: Path) -> tuple[dict, Path, dict]:
    env = os.environ.copy()
    env["GAPP_SKIP_MOBILE_BUILDS"] = "1"
    result = subprocess.run(
        [
            str(GAPP_BIN),
            "a field visit follow-up app",
            "--json",
            "--package-pool-root",
            str(tmp_path / "package-pool"),
            "--queue-root",
            str(tmp_path / "queue"),
            "--no-auto-launch-worker",
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    goal_dir = Path(payload["manifest_ref"]).parent
    manifest = json.loads((goal_dir / "manifest.json").read_text(encoding="utf-8"))
    return payload, goal_dir, manifest


def complete_chain_fixture(tmp_path: Path) -> tuple[Any, Path, dict, dict, dict]:
    _payload, goal_dir, manifest = run_goal(tmp_path)
    runtime = load_runtime_module()

    for record in manifest["story_execution_records"]:
        evidence_path = goal_dir / record["story_execution_evidence_ref"]
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        execution_path = goal_dir / evidence["evidence_refs"]["execution_seam"]
        execution = json.loads(execution_path.read_text(encoding="utf-8"))
        execution.update({
            "accepted_execution_seam": None,
            "seam_status": "replaced_by_source_pr",
            "pr_url": f"https://github.com/wangrenzhu-ola/automated-flutter-app-generator/pull/{30000 + record['order']}",
            "pr_status": "merged",
        })
        runtime.write_json(execution_path, execution)
        for key, patch in {
            "source_repo_readback": {"status": "pass", "blocker_code": None},
            "feature_acceptance": {"verdict": "PASS", "blocker_code": None},
            "black_box_verdict": {"verdict": "PASS", "blocker_code": None},
        }.items():
            path = goal_dir / evidence["evidence_refs"][key]
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload.update(patch)
            runtime.write_json(path, payload)
        evidence.update({
            "execution": {"pr_url": execution["pr_url"], "pr_status": "merged", "accepted_execution_seam": None, "seam_status": "replaced_by_source_pr", "artifact_ref": evidence["evidence_refs"]["execution_seam"]},
            "source_repo_readback": {"status": "pass", "artifact_ref": evidence["evidence_refs"]["source_repo_readback"]},
            "feature_acceptance": {"verdict": "PASS", "artifact_ref": evidence["evidence_refs"]["feature_acceptance"]},
            "black_box": {"verdict": "PASS", "artifact_ref": evidence["evidence_refs"]["black_box_verdict"], "blocker_code": None},
        })
        validation = runtime.validate_story_execution_evidence(goal_dir, evidence)
        evidence.update({"state": validation["status"], "blockers": validation["blockers"], "next_action": validation["next_action"], "artifact_lineage": validation["artifact_lineage"]})
        runtime.write_json(evidence_path, evidence)
        record.update({"state": validation["status"], "next_action": validation["next_action"], "blocked_checks": validation["blockers"]})

    queue = json.loads((goal_dir / manifest["story_execution_queue_ref"]).read_text(encoding="utf-8"))
    queue["records"] = manifest["story_execution_records"]
    queue["next_action"] = "ready_for_parent_rollup"
    runtime.write_json(goal_dir / manifest["story_execution_queue_ref"], queue)

    app_evidence = manifest["generated_app"]
    artifacts = {
        "android": goal_dir / "generated_app" / "build" / "app" / "outputs" / "flutter-apk" / "app-release.apk",
        "ios": goal_dir / "generated_app" / "build" / "ios" / "iphonesimulator" / "Runner.app",
    }
    artifacts["android"].parent.mkdir(parents=True, exist_ok=True)
    artifacts["android"].write_bytes(b"synthetic apk evidence")
    artifacts["ios"].mkdir(parents=True, exist_ok=True)
    (artifacts["ios"] / "Info.plist").write_text("synthetic ios evidence", encoding="utf-8")
    for lane, artifact in artifacts.items():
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
    chain = json.loads((goal_dir / final_refs["canonical_production_chain_ref"]).read_text(encoding="utf-8"))
    return runtime, goal_dir, manifest, verdict, chain


def test_complete_chain_exposes_a_package_and_engineering_on_same_record(tmp_path: Path):
    _runtime, _goal_dir, manifest, verdict, chain = complete_chain_fixture(tmp_path)

    assert verdict["verdict"] == "PASS", verdict
    assert chain["verdict"] == "PASS", chain
    assert set(chain["a_package_stages"]) >= set(chain["a_package_stage_order"]), chain
    assert all(chain["a_package_stages"][stage]["status"] == "pass" for stage in chain["a_package_stage_order"]), chain
    assert chain["engineering_decomposition"]["features"]["count"] >= 7, chain
    assert chain["engineering_decomposition"]["stories"]["count"] >= 10, chain
    assert chain["engineering_decomposition"]["gcw_evidence"]["count"] >= 10, chain
    assert chain["engineering_decomposition"]["production_queue"]["status"] == "pass", chain
    assert manifest["goal_id"] == chain["goal_id"], chain


def test_missing_market_intelligence_blocks_package_quality(tmp_path: Path):
    runtime, goal_dir, manifest, _verdict, _chain = complete_chain_fixture(tmp_path)
    manifest["artifact_evidence"]["market_intelligence"] = []

    verdict = runtime.evaluate_app_factory_package_quality(manifest, goal_dir)

    assert verdict["verdict"] == "BLOCK", verdict
    assert "missing_canonical_market_intelligence" in {item["code"] for item in verdict["canonical_chain_blocked_checks"]}, verdict


def test_missing_creative_stage_blocks_package_quality(tmp_path: Path):
    runtime, goal_dir, manifest, _verdict, _chain = complete_chain_fixture(tmp_path)
    manifest["artifact_evidence"]["creative"] = []

    verdict = runtime.evaluate_app_factory_package_quality(manifest, goal_dir)

    assert verdict["verdict"] == "BLOCK", verdict
    assert "missing_canonical_creative_stage" in {item["code"] for item in verdict["canonical_chain_blocked_checks"]}, verdict


def test_missing_or_blocked_acceptance_or_package_quality_blocks_complete_delivery(tmp_path: Path):
    runtime, goal_dir, manifest, _verdict, _chain = complete_chain_fixture(tmp_path)
    acceptance_ref = goal_dir / "acceptance" / "acceptance_report.json"
    acceptance_ref.unlink()

    verdict = runtime.evaluate_app_factory_package_quality(manifest, goal_dir)
    assert "missing_canonical_acceptance" in {item["code"] for item in verdict["canonical_chain_blocked_checks"]}, verdict

    runtime.write_json(acceptance_ref, {
        "schema_version": "canonical_acceptance_report.v1",
        "goal_id": manifest["goal_id"],
        "status": "blocked",
        "verdict": "BLOCK",
    })
    verdict = runtime.evaluate_app_factory_package_quality(manifest, goal_dir)
    assert verdict["verdict"] == "BLOCK", verdict
    assert "canonical_acceptance_blocked" in {item["code"] for item in verdict["canonical_chain_blocked_checks"]}, verdict
    chain = runtime.build_canonical_production_chain(manifest, goal_dir, package_quality={"verdict": "PASS"}, require_package_quality=True)
    assert chain["a_package_stages"]["acceptance"]["status"] == "blocked", chain
    assert chain["a_package_stages"]["acceptance"]["blocker_code"] == "acceptance_report_not_pass", chain

    runtime.write_json(acceptance_ref, {
        "schema_version": "canonical_acceptance_report.v1",
        "goal_id": manifest["goal_id"],
        "status": "pass",
        "verdict": "PASS",
    })
    (goal_dir / "package_quality_verdict.json").unlink()
    chain = runtime.build_canonical_production_chain(manifest, goal_dir, require_package_quality=True)
    assert chain["verdict"] == "BLOCK", chain
    assert "missing_canonical_package_quality" in {item["code"] for item in chain["blockers"]}, chain


def test_blocked_stage_gate_report_blocks_canonical_chain(tmp_path: Path):
    runtime, goal_dir, manifest, _verdict, _chain = complete_chain_fixture(tmp_path)
    market_gate = goal_dir / "market_intelligence" / "market_intelligence_gate_report.json"
    runtime.write_json(market_gate, {
        "schema_version": "market_intelligence_gate_report.v1",
        "goal_id": manifest["goal_id"],
        "status": "blocked",
        "verdict": "BLOCK",
    })

    verdict = runtime.evaluate_app_factory_package_quality(manifest, goal_dir)

    assert verdict["verdict"] == "BLOCK", verdict
    assert "canonical_market_intelligence_blocked" in {item["code"] for item in verdict["canonical_chain_blocked_checks"]}, verdict


def test_queue_readback_and_quality_share_canonical_chain_identity(tmp_path: Path):
    payload, goal_dir, _manifest = run_goal(tmp_path)
    chain = json.loads((goal_dir / "canonical_production_chain.json").read_text(encoding="utf-8"))
    quality = json.loads((goal_dir / "package_quality_verdict.json").read_text(encoding="utf-8"))
    job = json.loads(Path(payload["job_ref"]).read_text(encoding="utf-8"))
    readback = json.loads(Path(payload["production"]["story_readback_ref"]).read_text(encoding="utf-8"))
    board = json.loads(Path(payload["board_ref"]).read_text(encoding="utf-8"))

    assert quality["canonical_chain_id"] == chain["chain_id"], quality
    assert job["goal_lane"]["canonical_chain"]["chain_id"] == chain["chain_id"], job
    assert readback["canonical_chain"]["chain_id"] == chain["chain_id"], readback
    assert Path(job["artifact_refs"]["canonical_production_chain"]).samefile(goal_dir / "canonical_production_chain.json")
    assert board["jobs"][0]["artifact_refs"]["canonical_production_chain"] == job["artifact_refs"]["canonical_production_chain"], board
