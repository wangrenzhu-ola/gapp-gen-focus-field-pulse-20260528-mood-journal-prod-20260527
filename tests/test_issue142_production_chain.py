#!/usr/bin/env python3
"""Issue #142 adversarial production-chain regressions."""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"
GAPP_QUEUE_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp_queue.py"
RUNTIME_PATH = REPO_ROOT / "skills" / "gapp" / "references" / "goal_mode_runtime.py"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gapp = _load_module("gapp_issue142", GAPP_PATH)
gapp_queue = _load_module("gapp_queue_issue142", GAPP_QUEUE_PATH)
runtime = _load_module("goal_mode_runtime_issue142", RUNTIME_PATH)


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def test_package_preview_requests_classify_as_high_complexity_production_lane() -> None:
    for intent in ("产包看看", "手机端截图验收", "preview package", "real mobile artifact"):
        classification = gapp.classify_gapp_request(intent)
        assert classification["complexity"] == "high", classification
        assert classification["lane"] == "production", classification
        assert classification["requires_worker_backed_production"] is True, classification
        assert classification["blocked_preview_substitutes"] is True, classification


def test_dispatch_attempt_records_command_without_execution_claim(tmp_path: Path) -> None:
    goal_root = tmp_path / "package-pool" / "goals" / "goal-142"
    _write_json(goal_root / "manifest.json", {"goal_id": "goal-142"})
    _write_json(goal_root / "story_execution_queue.json", {"records": []})
    job = gapp_queue.record_goal_lane_job(
        queue_root=tmp_path / "queue",
        package_pool_root=tmp_path / "package-pool",
        goal_id="goal-142",
        app_name="Issue 142 Fixture",
        intent="preview package",
        manifest_ref=goal_root / "manifest.json",
        router_readback_ref=goal_root / "router_readback.json",
        story_execution_queue_ref="story_execution_queue.json",
        story_execution_evidence_refs=[],
        gcw_run_refs=[],
        final_refs={},
        executor_policy={"executor_label": "worker-a", "fallback_policy": "fail_closed"},
    )
    dispatch = json.loads(Path(job["artifact_refs"]["dispatch_attempt"]).read_text(encoding="utf-8"))
    persisted = json.loads(Path(job["artifact_refs"]["job"]).read_text(encoding="utf-8"))

    assert dispatch["status"] == "blocked", dispatch
    assert "Command construction is recorded" in dispatch["truth_boundary"], dispatch
    assert "worker_launch" not in persisted["artifact_refs"], persisted
    assert persisted["schema_version"] == gapp_queue.CURRENT_JOB_SCHEMA_VERSION, persisted


def _worker_completion_fixture(tmp_path: Path, *, story_count: int = 2) -> tuple[Path, dict[str, Any], dict[str, str], Path]:
    queue_root = tmp_path / "queue"
    job_id = "job-issue142"
    goal_id = "goal-issue142"
    job_root = gapp_queue.job_dir(queue_root, job_id)
    evidence_dir = job_root / "evidence"
    evidence_dir.mkdir(parents=True)
    story_refs = []
    for index in range(story_count):
        story_ref = job_root / f"story_{index}.json"
        _write_json(story_ref, {"story_id": f"S{index}"})
        story_refs.append(str(story_ref))
    refs: dict[str, str] = {}
    for key in gapp_queue.REQUIRED_WORKER_EVIDENCE:
        refs[key] = str(_write_json(evidence_dir / f"{key}.json", {
            "status": "pass",
            "verdict": "pass",
            "job_id": job_id,
            "goal_id": goal_id,
            "story_count": story_count,
        }))
    job = {
        "schema_version": gapp_queue.CURRENT_JOB_SCHEMA_VERSION,
        "job_id": job_id,
        "goal_id": goal_id,
        "goal_lane": {"story_execution_evidence_refs": story_refs},
        "artifact_refs": {},
    }
    readback_ref = job_root / "worker_readback.json"
    return queue_root, job, refs, readback_ref


def test_single_manual_pr_url_cannot_close_story_source_pr_gate(tmp_path: Path) -> None:
    queue_root, job, refs, readback_ref = _worker_completion_fixture(tmp_path)
    source_pr = Path(refs["story_source_pr"])
    payload = json.loads(source_pr.read_text(encoding="utf-8"))
    payload["pr_url"] = "https://github.com/wangrenzhu-ola/automated-flutter-app-generator/pull/142"
    payload["pr_status"] = "merged"
    source_pr.write_text(json.dumps(payload), encoding="utf-8")
    readback = {
        "status": "pass",
        "job_id": job["job_id"],
        "goal_id": job["goal_id"],
        "story_count": 2,
        "evidence_refs": refs,
    }

    blocker, normalized = gapp_queue._worker_completion_blocker(queue_root, job, readback, readback_ref)

    assert blocker == "worker story_source_pr evidence must include one real source PR per Story", (blocker, normalized)
    assert "story_source_pr" not in normalized, normalized


def _quality_job(tmp_path: Path, package_quality: dict[str, Any], canonical: dict[str, Any] | None = None) -> tuple[Path, dict[str, Any]]:
    queue_root = tmp_path / "queue"
    job_id = "job-quality"
    goal_id = "goal-quality"
    job_root = gapp_queue.job_dir(queue_root, job_id)
    pool = tmp_path / "package-pool"
    goal_root = pool / "goals" / goal_id
    pq_ref = _write_json(goal_root / "package_quality_verdict.json", package_quality)
    chain_ref = _write_json(goal_root / "canonical_production_chain.json", canonical or {
        "goal_id": goal_id,
        "verdict": "PASS",
        "chain_id": "goal-quality::single-app-production-chain",
    })
    job = {
        "job_id": job_id,
        "goal_id": goal_id,
        "goal_lane": {
            "package_pool_root": str(pool),
            "story_execution_evidence_refs": ["gcw/S0/story_execution_evidence.json", "gcw/S1/story_execution_evidence.json"],
        },
        "artifact_refs": {
            "package_quality_verdict": str(pq_ref),
            "canonical_production_chain": str(chain_ref),
        },
    }
    job_root.mkdir(parents=True, exist_ok=True)
    return queue_root, job


def _passing_package_quality() -> dict[str, Any]:
    return {
        "goal_id": "goal-quality",
        "verdict": "PASS",
        "mobile_release_delivery_verdict": "PASS",
        "canonical_chain_id": "goal-quality::single-app-production-chain",
        "story_execution": {"done": 2, "total": 2},
        "screenshots": {"runtime_screenshot_count": 4},
        "build_lanes": {
            "android": {"status": "pass", "artifact_exists": True},
            "ios": {"status": "pass", "artifact_exists": True},
        },
    }


def test_package_quality_verdict_block_is_authoritative(tmp_path: Path) -> None:
    quality = _passing_package_quality()
    quality["verdict"] = "BLOCK"
    queue_root, job = _quality_job(tmp_path, quality)

    blocker = gapp_queue._worker_quality_gate_blocker(queue_root, job)

    assert blocker == "package_quality_verdict is not PASS: BLOCK", blocker


def test_missing_runtime_screenshots_and_ios_evidence_block_worker_quality(tmp_path: Path) -> None:
    quality = _passing_package_quality()
    quality["screenshots"]["runtime_screenshot_count"] = 0
    queue_root, job = _quality_job(tmp_path, quality)
    assert gapp_queue._worker_quality_gate_blocker(queue_root, job) == "package_quality_verdict lacks runtime mobile screenshot evidence"

    quality = _passing_package_quality()
    quality["build_lanes"]["ios"]["artifact_exists"] = False
    queue_root, job = _quality_job(tmp_path / "ios", quality)
    assert gapp_queue._worker_quality_gate_blocker(queue_root, job) == "package_quality_verdict lacks ios mobile artifact evidence"


def test_split_lineage_quality_artifact_blocks_completion(tmp_path: Path) -> None:
    quality = _passing_package_quality()
    quality["goal_id"] = "other-goal"
    queue_root, job = _quality_job(tmp_path, quality)

    blocker = gapp_queue._worker_quality_gate_blocker(queue_root, job)

    assert blocker == "package_quality_verdict goal_id does not match current goal", blocker


def test_all_blocked_story_states_keep_package_quality_blocked(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GAPP_SKIP_MOBILE_BUILDS", "1")
    pool = tmp_path / "pool"
    goal_id = "GLG-ISSUE142"
    with contextlib.redirect_stdout(io.StringIO()):
        runtime.cmd_init(argparse.Namespace(package_pool_root=str(pool), goal_id=goal_id, app_name="Issue 142 App", category="utility"))
        runtime.cmd_plan(argparse.Namespace(package_pool_root=str(pool), goal_id=goal_id))
        runtime.cmd_materialize_app_factory(argparse.Namespace(package_pool_root=str(pool), goal_id=goal_id, intent="preview package", min_stories="10"))
    goal_root = pool / "goals" / goal_id
    manifest = runtime.read_json(goal_root / "manifest.json")

    verdict = runtime.evaluate_app_factory_package_quality(manifest, goal_root)

    assert verdict["verdict"] == "BLOCK", verdict
    assert verdict["story_execution"]["blocked"] == verdict["story_execution"]["total"], verdict
    assert "package_quality_verdict.json" not in json.dumps(verdict.get("truth_boundary", "")), verdict


def test_prompt_semantic_drift_blocks_luggage_certificate_to_timer_profile(tmp_path: Path) -> None:
    goal_root = tmp_path / "goal"
    manifest = {
        "goal_id": "goal-drift",
        "app_name": "Luggage Certificate Assistant",
        "app_factory": {"intent": "帮我做一个行李和证件助手"},
        "stories": [],
        "gcw_runs": [],
        "story_execution_records": [],
        "final_lineage": {
            "package_profile_ref": "package_profile.json",
            "source_inventory_ref": "generated_app/source_inventory.json",
            "generated_app_materialization_ref": "generated_app/materialization_report.json",
        },
    }
    _write_json(goal_root / "package_profile.json", {
        "materialization_domain": "focus_timer",
        "template": "timer_tracker",
        "app_name": "Luggage Certificate Assistant",
        "intent": "帮我做一个行李和证件助手",
        "feature_modules": [{"module_id": "focus_timer", "title": "Pomodoro focus timer"}],
    })
    _write_json(goal_root / "generated_app/source_inventory.json", {
        "feature_modules": [{"module_id": "timer_tracker", "title": "Focus timer"}],
        "dart_source_count": 12,
        "test_file_count": 1,
    })
    _write_json(goal_root / "generated_app/materialization_report.json", {"materialization_domain": "focus_timer"})

    verdict = runtime.evaluate_app_factory_package_quality(manifest, goal_root)
    codes = {item["code"] for item in verdict["orchestration_blocked_checks"]}

    assert "prompt_template_semantic_drift" in codes, verdict
