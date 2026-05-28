#!/usr/bin/env python3
"""Issue #104 coverage for the default /gapp production-lane bridge."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_BIN = REPO_ROOT / "bin" / "gapp"


def run_gapp(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    merged_env.pop("CODEX_HOME", None)
    merged_env["GAPP_SKIP_MOBILE_BUILDS"] = "1"
    if env:
        merged_env.update(env)
    return subprocess.run([str(GAPP_BIN), *args], cwd=REPO_ROOT, text=True, capture_output=True, check=False, env=merged_env)


def run_json(*args: str, expected_returncodes: set[int] | None = None) -> dict:
    result = run_gapp(*args)
    expected_returncodes = expected_returncodes or {0, 2}
    assert result.returncode in expected_returncodes, result.stderr + result.stdout
    return json.loads(result.stdout)


def test_help_exposes_queue_and_board_commands():
    result = run_gapp("--help")
    assert result.returncode == 0, result.stderr
    assert "queue" in result.stdout, result.stdout
    assert "board" in result.stdout, result.stdout


def test_naked_gapp_json_auto_launches_default_worker_and_returns_job_queue_board_refs(tmp_path: Path):
    pool = tmp_path / "package-pool"
    queue_root = tmp_path / "queue"
    payload = run_json(
        "做一个现场巡检拍照记录 App",
        "--json",
        "--package-pool-root",
        str(pool),
        "--queue-root",
        str(queue_root),
        "--executor-label",
        "gpt-pro-account-6",
        expected_returncodes={0, 2},
    )

    assert payload["status"] == "blocked", payload
    assert payload["job_id"], payload
    assert Path(payload["job_ref"]).is_file(), payload
    assert Path(payload["queue_ref"]).is_dir(), payload
    assert Path(payload["board_ref"]).is_file(), payload
    assert Path(payload["dispatch_attempt_ref"]).is_file(), payload
    assert Path(payload["package_builder_lane_ref"]).is_file(), payload
    assert Path(payload["production"]["package_builder_lane_ref"]).is_file(), payload
    assert payload["story_execution_queue_ref"] == "story_execution_queue.json", payload
    assert len(payload["story_execution_evidence_refs"]) >= 10, payload
    assert payload["production"]["status"] == "blocked", payload
    assert payload["production"]["worker_launch"]["attempted"] is True, payload
    assert payload["production"]["worker_launch"]["result"]["launched"] is True, payload
    assert payload["production"]["worker_sync"]["attempted"] is True, payload
    assert payload["production"]["worker_sync"]["result"]["status"] == "blocked", payload
    worker_launch_ref = Path(payload["production"]["worker_launch"]["result"]["worker_launch_ref"])
    assert worker_launch_ref.is_file(), payload
    readback_ref = Path(payload["package_pool_root"]) / "goals" / payload["goal_id"] / "worker_adapter" / "gapp_gcw_worker_readback.json"
    deadline = time.time() + 3
    while time.time() < deadline and not readback_ref.exists():
        time.sleep(0.05)
    worker_readback = json.loads(readback_ref.read_text(encoding="utf-8"))
    assert worker_readback["story_count"] >= 10, worker_readback
    assert payload["production"]["executor"]["label"] == "gpt-pro-account-6", payload


def test_naked_gapp_without_executor_label_still_auto_launches_bundled_worker(tmp_path: Path):
    queue_root = tmp_path / "queue"
    payload = run_json(
        "a lightweight inventory count app",
        "--json",
        "--package-pool-root",
        str(tmp_path / "package-pool"),
        "--queue-root",
        str(queue_root),
        expected_returncodes={0, 2},
    )

    assert payload["production"]["status"] == "blocked", payload
    assert payload["production"]["executor"]["label"] == "bundled-gapp-gcw-worker", payload
    assert payload["production"]["worker_launch"]["result"]["launched"] is True, payload

    synced = None
    deadline = time.time() + 3
    while time.time() < deadline:
        result = run_gapp("queue", "sync-worker", "--json", "--queue-root", str(queue_root), payload["job_id"])
        assert result.returncode in {0, 2}, result.stderr + result.stdout
        synced = json.loads(result.stdout)
        if synced["status"] == "blocked":
            break
        time.sleep(0.05)
    assert synced and synced["status"] == "blocked", synced
    assert synced["job"]["status"] == "blocked", synced
    assert "not pass/done" in synced["blocker"] or "not PASS" in synced["blocker"], synced
    assert synced["job"]["progress"]["percent"] < 100, synced


def test_queue_and_board_read_from_persisted_goal_story_state(tmp_path: Path):
    pool = tmp_path / "package-pool"
    queue_root = tmp_path / "queue"
    payload = run_json(
        "a maintenance checklist app with offline visit history",
        "--json",
        "--package-pool-root",
        str(pool),
        "--queue-root",
        str(queue_root),
    )

    job = json.loads(Path(payload["job_ref"]).read_text(encoding="utf-8"))
    board = run_json("board", "--queue-root", str(queue_root), "--format", "json")
    listed = run_json("queue", "list", "--queue-root", str(queue_root))

    assert listed["jobs"][0]["job_id"] == payload["job_id"], listed
    assert board["jobs"][0]["job_id"] == payload["job_id"], board
    assert job["goal_lane"]["manifest_ref"] == payload["manifest_ref"], job
    assert job["goal_lane"]["story_execution_queue_ref"] == payload["story_execution_queue_ref"], job
    assert job["goal_lane"]["story_execution_evidence_refs"] == payload["story_execution_evidence_refs"], job
    assert job["goal_lane"]["package_builder_lane_ref"] == payload["package_builder_lane_ref"], job
    assert Path(job["artifact_refs"]["package_builder_lane"]).is_file(), job
    assert Path(job["artifact_refs"]["story_execution_queue"]).is_file(), job


def test_lease_label_and_dispatch_command_are_surfaced_without_secrets(tmp_path: Path):
    pool = tmp_path / "package-pool"
    queue_root = tmp_path / "queue"
    payload = run_json(
        "a route planner for appliance repair teams",
        "--json",
        "--package-pool-root",
        str(pool),
        "--queue-root",
        str(queue_root),
        "--executor-pool",
        "infra-brain-pro",
        "--executor-label",
        "gpt-pro-account-6",
        "--worker-command",
        "codex-gcw-worker --profile production",
        expected_returncodes={0, 2},
    )
    dispatch = json.loads(Path(payload["dispatch_attempt_ref"]).read_text(encoding="utf-8"))
    blob = json.dumps(dispatch).lower()

    assert dispatch["lease_label"] == "gpt-pro-account-6", dispatch
    assert dispatch["executor_pool"] == "infra-brain-pro", dispatch
    assert dispatch["command"][:3] == ["codex-gcw-worker", "--profile", "production"], dispatch
    assert "--goal-id" in dispatch["command"], dispatch
    assert payload["goal_id"] in dispatch["command"], dispatch
    assert "token" not in blob
    assert "refresh" not in blob


def test_worker_command_parses_quotes_and_redacts_split_secrets(tmp_path: Path):
    pool = tmp_path / "package-pool"
    queue_root = tmp_path / "queue"
    payload = run_json(
        "a field audit punch list app",
        "--json",
        "--package-pool-root",
        str(pool),
        "--queue-root",
        str(queue_root),
        "--worker-command",
        'codex-gcw-worker --profile "prod lane" --token supersecret123 --api-key=abc123secret',
        expected_returncodes={0, 2},
    )
    dispatch_text = Path(payload["dispatch_attempt_ref"]).read_text(encoding="utf-8")
    dispatch = json.loads(dispatch_text)

    assert dispatch["command"][:3] == ["codex-gcw-worker", "--profile", "prod lane"], dispatch
    assert "--token" in dispatch["command"], dispatch
    assert "[REDACTED]" in dispatch["command"], dispatch
    assert "--api-key=[REDACTED]" in dispatch["command"], dispatch
    assert "supersecret123" not in dispatch_text
    assert "abc123secret" not in dispatch_text


def test_missing_worker_pr_readback_and_black_box_evidence_stays_blocked(tmp_path: Path):
    pool = tmp_path / "package-pool"
    queue_root = tmp_path / "queue"
    payload = run_json(
        "a warehouse cycle count app",
        "--json",
        "--package-pool-root",
        str(pool),
        "--queue-root",
        str(queue_root),
        "--no-auto-launch-worker",
    )

    status = run_json("queue", "status", "--queue-root", str(queue_root), payload["job_id"])
    readback = json.loads(Path(payload["production"]["story_readback_ref"]).read_text(encoding="utf-8"))
    dispatch = json.loads(Path(payload["dispatch_attempt_ref"]).read_text(encoding="utf-8"))

    assert status["status"] == "blocked", status
    assert "fail_closed" in status["blocker"], status
    assert dispatch["status"] == "blocked", dispatch
    assert readback["status"] == "blocked", readback
    assert set(readback["missing_required_evidence"]) >= {
        "real_gcw_or_codex_worker_launch",
        "story_source_pr",
        "source_repo_readback_pass",
        "package_builder_lane_pass",
        "feature_acceptance_pass",
        "black_box_evidence_pass",
    }, readback
