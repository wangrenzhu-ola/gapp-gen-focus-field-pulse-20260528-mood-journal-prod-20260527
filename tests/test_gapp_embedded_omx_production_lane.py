#!/usr/bin/env python3
"""Regression tests for `/gapp generate` embedded OMX production lane."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"
BIN_GAPP = REPO_ROOT / "bin" / "gapp"


def _load_gapp() -> Any:
    spec = importlib.util.spec_from_file_location("gapp_embedded_omx", GAPP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _run_gapp(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(BIN_GAPP), *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False)


def _complete_mock_omx_evidence(root: Path) -> Path:
    evidence = root / "omx-fixture"
    _write_json(evidence / "stories.json", [
        {"story_id": "G001", "title": "Build runtime package lane", "objective": "Implement package flow"},
        {"story_id": "G002", "title": "Capture mobile screenshots", "objective": "Produce runtime screenshots"},
    ])
    (evidence / "ledger.jsonl").write_text(
        '\n'.join([
            json.dumps({"event": "created", "goal_id": "G001"}),
            json.dumps({"event": "team_completed", "goal_id": "G001"}),
            json.dumps({"event": "ultraqa_passed", "goal_id": "G002"}),
        ]) + '\n',
        encoding="utf-8",
    )
    _write_json(evidence / "team_runs.json", [
        {"story_id": "G001", "status": "PASS", "worker_id": "worker-a", "worker_evidence_ref": "workers/G001.json"},
        {"story_id": "G002", "status": "PASS", "worker_id": "worker-b", "worker_evidence_ref": "workers/G002.json"},
    ])
    _write_json(evidence / "ultraqa_story.json", [
        {"story_id": "G001", "verdict": "PASS", "report_ref": "qa/G001.json"},
        {"story_id": "G002", "verdict": "PASS", "report_ref": "qa/G002.json"},
    ])
    _write_json(evidence / "ultraqa_integration.json", {
        "verdict": "PASS",
        "runtime_screenshot_count": 2,
        "mobile_release_delivery_verdict": "PASS",
    })
    _write_json(evidence / "package_artifacts.json", {
        "mobile_package_ref": "dist/app-release.apk",
        "runtime_screenshots": ["screens/home.png", "screens/result.png"],
    })
    return evidence


def test_production_intents_route_generate_to_embedded_omx_not_legacy_local_path() -> None:
    gapp = _load_gapp()
    classification = gapp.classify_gapp_request("手机端截图 preview package runtime screenshot")

    assert gapp.production_intent_requires_embedded_omx(classification) is True
    assert classification["lane"] == "production"
    assert classification["requires_worker_backed_production"] is True


def test_generate_production_intent_blocks_without_omx_or_worker_evidence(tmp_path: Path) -> None:
    output = tmp_path / "blocked"
    result = _run_gapp([
        "run",
        "preview package runtime screenshot",
        "--output-dir",
        str(output),
        "--omx-bin",
        str(tmp_path / "missing-omx"),
        "--no-omx-team-monitor",
        "--json",
    ])

    assert result.returncode == 2, result.stdout + result.stderr
    manifest = json.loads((output / "gapp_manifest.json").read_text(encoding="utf-8"))
    verdict = json.loads((output / "package_quality_verdict.json").read_text(encoding="utf-8"))

    assert manifest["status"] == "BLOCK"
    assert verdict["verdict"] == "BLOCK"
    assert "embedded_omx_production_lane" in manifest["steps"]
    assert "flutter_project" not in manifest["steps"]
    assert "omx_runtime_available_or_mocked" in verdict["blocked_checks"]
    assert "team_worker_evidence" in verdict["blocked_checks"]
    assert "story_ultraqa_evidence" in verdict["blocked_checks"]
    assert "integration_ultraqa_evidence" in verdict["blocked_checks"]
    assert "manual preview" in verdict["claim_boundary"]
    assert manifest["orchestration"]["orchestration_owner"] == "gapp"
    assert manifest["orchestration"]["execution_owner"] == "OMX engineering delivery team"
    assert {phase["phase"] for phase in manifest["orchestration"]["expected_phases"]} >= {"ralplan", "team", "story_ultraqa", "integration_ultraqa"}
    assert Path(manifest["orchestration"]["artifact_refs"]["brief"]).exists()
    assert Path(manifest["orchestration"]["artifact_refs"]["feature_inventory"]).exists()
    assert Path(manifest["orchestration"]["artifact_refs"]["omx_run"]).exists()
    assert Path(manifest["orchestration"]["artifact_refs"]["omx_ledger"]).exists()


def test_generate_production_intent_can_pass_with_complete_mocked_omx_evidence(tmp_path: Path) -> None:
    """With complete OMX evidence but no live market, verdict is BLOCK only for live market gate.

    Issue #146: formal PASS requires live market readback. This test verifies OMX
    evidence completeness by checking that the ONLY blockers are market-related.
    """
    evidence = _complete_mock_omx_evidence(tmp_path)
    output = tmp_path / "passed"
    result = _run_gapp([
        "run",
        "产包并给手机端截图",
        "--output-dir",
        str(output),
        "--omx-bin",
        str(tmp_path / "missing-omx"),
        "--omx-evidence-dir",
        str(evidence),
        "--no-live-market-fetch",
        "--no-live-competitor-search",
        "--no-omx-team-monitor",
        "--json",
    ])

    assert result.returncode == 2, result.stdout + result.stderr
    manifest = json.loads((output / "gapp_manifest.json").read_text(encoding="utf-8"))
    verdict = json.loads((output / "package_quality_verdict.json").read_text(encoding="utf-8"))

    assert manifest["status"] == "BLOCK"
    assert verdict["verdict"] == "BLOCK"
    non_market_blockers = [b for b in verdict["blocked_checks"] if "market" not in b and "competitor" not in b]
    assert non_market_blockers == [], f"Expected only market blockers, got: {non_market_blockers}"
    assert "live_market_readback_not_pass" in verdict["blocked_checks"]
    assert verdict["story_execution"]["story_count"] == 2
    assert verdict["story_execution"]["team_run_count"] == 2
    assert verdict["story_execution"]["team_covers_stories"] is True
    assert verdict["story_execution"]["story_ultraqa_count"] == 2
    assert verdict["story_execution"]["story_ultraqa_covers_stories"] is True
    assert verdict["screenshots"]["runtime_screenshot_count"] == 2
    assert manifest["orchestration"]["evidence_dir"] == str(evidence)
    assert manifest["orchestration"]["truth_boundary"].startswith("gapp owns orchestration artifacts")


def test_mismatched_story_omx_evidence_cannot_pass(tmp_path: Path) -> None:
    evidence = _complete_mock_omx_evidence(tmp_path)
    _write_json(evidence / "team_runs.json", [
        {"story_id": "WRONG1", "status": "PASS", "worker_id": "worker-a", "worker_evidence_ref": "workers/W1.json"},
        {"story_id": "WRONG2", "status": "PASS", "worker_id": "worker-b", "worker_evidence_ref": "workers/W2.json"},
    ])
    _write_json(evidence / "ultraqa_story.json", [
        {"story_id": "WRONG1", "verdict": "PASS", "report_ref": "qa/W1.json"},
        {"story_id": "WRONG2", "verdict": "PASS", "report_ref": "qa/W2.json"},
    ])
    output = tmp_path / "mismatched"
    result = _run_gapp([
        "run",
        "产包 手机端截图",
        "--output-dir",
        str(output),
        "--omx-bin",
        str(tmp_path / "missing-omx"),
        "--omx-evidence-dir",
        str(evidence),
        "--no-omx-team-monitor",
        "--json",
    ])

    assert result.returncode == 2, result.stdout + result.stderr
    verdict = json.loads((output / "package_quality_verdict.json").read_text(encoding="utf-8"))
    assert verdict["verdict"] == "BLOCK"
    assert "team_worker_evidence" in verdict["blocked_checks"]
    assert "story_ultraqa_evidence" in verdict["blocked_checks"]
    assert verdict["story_execution"]["team_covers_stories"] is False
    assert verdict["story_execution"]["story_ultraqa_covers_stories"] is False


def test_goal_production_intent_enters_embedded_omx_lane(tmp_path: Path) -> None:
    output = tmp_path / "goal-lane"
    result = _run_gapp([
        "run",
        "请产包并发手机端截图",
        "--output-dir",
        str(output),
        "--no-omx-team-monitor",
        "--json",
    ])

    assert result.returncode == 2, result.stdout + result.stderr
    manifest = json.loads((output / "gapp_manifest.json").read_text(encoding="utf-8"))
    assert manifest["orchestration"]["orchestration_owner"] == "gapp"
    assert manifest["orchestration"]["execution_owner"] == "OMX engineering delivery team"
    assert "omx ralplan + omx ultragoal" not in (result.stdout + result.stderr)


def test_pipeline_mode_writes_pipeline_state_artifacts(tmp_path: Path) -> None:
    """U7: Default pipeline mode writes prd.json, file_blueprint.json, page_data_matrix.json."""
    output = tmp_path / "pipeline-mode"
    result = _run_gapp([
        "run",
        "preview package runtime screenshot",
        "--output-dir",
        str(output),
        "--omx-bin",
        str(tmp_path / "missing-omx"),
        "--no-omx-team-monitor",
        "--json",
    ])

    assert result.returncode == 2, result.stdout + result.stderr

    pipeline_state = output / "pipeline_state"
    assert pipeline_state.exists(), "pipeline_state directory should be created"
    assert (pipeline_state / "prd.json").exists()
    assert (pipeline_state / "file_blueprint.json").exists()
    assert (pipeline_state / "page_data_matrix.json").exists()

    prd = json.loads((pipeline_state / "prd.json").read_text())
    assert prd["schema_version"] == "gapp-prd.v1"
    assert "design_spec" in prd
    assert "functional_contracts" in prd

    blueprint = json.loads((pipeline_state / "file_blueprint.json").read_text())
    assert isinstance(blueprint, list)
    assert len(blueprint) >= 5


def test_no_pipeline_skips_pipeline_state(tmp_path: Path) -> None:
    """U7: --no-pipeline preserves legacy behavior with no pipeline_state."""
    output = tmp_path / "no-pipeline"
    result = _run_gapp([
        "run",
        "preview package runtime screenshot",
        "--output-dir",
        str(output),
        "--omx-bin",
        str(tmp_path / "missing-omx"),
        "--no-omx-team-monitor",
        "--no-pipeline",
        "--json",
    ])

    assert result.returncode == 2, result.stdout + result.stderr

    pipeline_state = output / "pipeline_state"
    assert not pipeline_state.exists(), "pipeline_state should NOT be created with --no-pipeline"

    manifest = json.loads((output / "gapp_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "BLOCK"


def test_pipeline_writes_stage_trackers(tmp_path: Path) -> None:
    """U7: Pipeline execution writes per-stage tracker files."""
    output = tmp_path / "trackers"
    _run_gapp([
        "run",
        "preview package runtime screenshot",
        "--output-dir",
        str(output),
        "--omx-bin",
        str(tmp_path / "missing-omx"),
        "--no-omx-team-monitor",
        "--json",
    ])

    pipeline_state = output / "pipeline_state"
    trackers = list(pipeline_state.glob("*_tracker.json"))
    tracker_names = {t.stem for t in trackers}
    # The pipeline runs implement -> design_polish -> integration_review
    # but BLOCKs at the first stage since flutter SDK is unavailable
    assert "implement_tracker" in tracker_names

