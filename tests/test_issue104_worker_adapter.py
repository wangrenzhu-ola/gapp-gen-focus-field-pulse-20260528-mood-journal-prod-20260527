#!/usr/bin/env python3
"""Issue #104 worker-adapter launch coverage."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_BIN = REPO_ROOT / "bin" / "gapp"


def run_gapp(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("CODEX_HOME", None)
    env["GAPP_SKIP_MOBILE_BUILDS"] = "1"
    return subprocess.run([str(GAPP_BIN), *args], cwd=REPO_ROOT, text=True, capture_output=True, check=False, env=env)


def run_json(*args: str, expected_returncodes: set[int] | None = None) -> dict:
    result = run_gapp(*args)
    expected_returncodes = expected_returncodes or {0, 2}
    assert result.returncode in expected_returncodes, result.stderr + result.stdout
    return json.loads(result.stdout)


def route_job(tmp_path: Path, worker_command: str) -> dict:
    return run_json(
        "a production handoff checklist app",
        "--json",
        "--package-pool-root",
        str(tmp_path / "package-pool"),
        "--queue-root",
        str(tmp_path / "queue"),
        "--executor-label",
        "test-worker-label",
        "--worker-command",
        worker_command,
        "--no-auto-launch-worker",
    )


def test_launch_worker_starts_recorded_command_and_writes_evidence(tmp_path: Path):
    marker = tmp_path / "worker.marker"
    worker = tmp_path / "worker.py"
    worker.write_text(
        "\n".join(
            [
                "import os",
                "import pathlib",
                "import sys",
                "import time",
                "pathlib.Path(sys.argv[1]).write_text(os.environ.get('GAPP_WORKER_PRODUCTION_MODE', ''), encoding='utf-8')",
                "time.sleep(0.2)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    payload = route_job(tmp_path, f"{sys.executable} {worker} {marker}")

    launched = run_json("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    evidence_ref = Path(launched["worker_launch_ref"])
    evidence = json.loads(evidence_ref.read_text(encoding="utf-8"))
    job = json.loads(Path(payload["job_ref"]).read_text(encoding="utf-8"))
    board = json.loads(Path(payload["board_ref"]).read_text(encoding="utf-8"))

    deadline = time.time() + 3
    while time.time() < deadline and not marker.exists():
        time.sleep(0.05)

    assert launched["launched"] is True, launched
    assert launched["job"]["status"] == "running", launched
    assert evidence["status"] == "running", evidence
    assert evidence["pid"] > 0, evidence
    assert evidence["session_id"], evidence
    assert Path(evidence["logs"]["stdout"]).is_file(), evidence
    assert Path(evidence["logs"]["stderr"]).is_file(), evidence
    assert evidence["lease_label"] == "test-worker-label", evidence
    assert marker.read_text(encoding="utf-8") == "1"
    assert job["status"] == "running", job
    assert job["artifact_refs"]["worker_launch"] == str(evidence_ref), job
    assert board["jobs"][0]["status"] == "running", board


def test_sync_worker_rejects_unsafe_requested_job_id_without_writing_outside_queue(tmp_path: Path):
    queue_root = tmp_path / "queue"
    escape_root = tmp_path / "escape"
    escape_root.mkdir(parents=True)
    (escape_root / "job.json").write_text(json.dumps({"job_id": "../../escape", "artifact_refs": {"worker_launch": str(escape_root / "worker_launch.json")}}), encoding="utf-8")
    (escape_root / "worker_launch.json").write_text(json.dumps({"pid": 999999, "status": "running"}), encoding="utf-8")

    result = run_gapp("queue", "sync-worker", "--queue-root", str(queue_root), "../../escape")

    assert result.returncode == 2, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    assert payload["blocker"] == "requested job_id is not path-safe", payload
    assert not (escape_root / "gate_evidence.json").exists()


def test_sync_worker_marks_external_completion_done_when_required_evidence_passes(tmp_path: Path):
    worker = tmp_path / "completion_worker.py"
    worker.write_text(
        "\n".join(
            [
                "import json, os, pathlib",
                "root = pathlib.Path(os.environ['GAPP_QUEUE_ROOT']) / 'jobs' / os.environ['GAPP_JOB_ID']",
                "evidence = root / 'worker_completion_evidence'",
                "evidence.mkdir(parents=True, exist_ok=True)",
                "job_id = os.environ['GAPP_JOB_ID']",
                "goal_id = os.environ['GAPP_GOAL_ID']",
                "story_count = len(json.loads(pathlib.Path(os.environ['GAPP_QUEUE_ROOT'], 'jobs', job_id, 'job.json').read_text()).get('goal_lane', {}).get('story_execution_evidence_refs', []))",
                "story_source_pr = evidence / 'story_source_pr.json'",
                "story_source_pr.write_text(json.dumps({'status': 'pass', 'verdict': 'pass', 'job_id': job_id, 'goal_id': goal_id, 'story_count': story_count, 'pr_url': 'https://github.com/wangrenzhu-ola/automated-flutter-app-generator/pull/110'}), encoding='utf-8')",
                "for name in ['source_repo_readback', 'package_builder_lane', 'feature_acceptance', 'black_box_evidence']:",
                "    (evidence / f'{name}.json').write_text(json.dumps({'status': 'pass', 'verdict': 'pass', 'job_id': job_id, 'goal_id': goal_id, 'story_count': story_count}), encoding='utf-8')",
                "readback = evidence / 'worker_readback.json'",
                "payload = {'status': 'pass', 'job_id': job_id, 'goal_id': goal_id, 'story_count': story_count, 'evidence_refs': {'story_source_pr': str(story_source_pr), 'source_repo_readback': str(evidence / 'source_repo_readback.json'), 'package_builder_lane': str(evidence / 'package_builder_lane.json'), 'feature_acceptance': str(evidence / 'feature_acceptance.json'), 'black_box_evidence': str(evidence / 'black_box_evidence.json')}}",
                "readback.write_text(json.dumps(payload), encoding='utf-8')",
                "print(json.dumps({'status': 'done', 'readback_ref': str(readback)}), flush=True)",
            ]
        ) + "\n",
        encoding="utf-8",
    )
    payload = route_job(tmp_path, f"{sys.executable} {worker}")
    job = json.loads(Path(payload["job_ref"]).read_text(encoding="utf-8"))
    Path(job["artifact_refs"]["package_quality_verdict"]).write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    Path(job["artifact_refs"]["canonical_production_chain"]).write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
    launched = run_json("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    deadline = time.time() + 3
    synced = None
    while time.time() < deadline:
        result = run_gapp("queue", "sync-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])
        if result.returncode == 0:
            synced = json.loads(result.stdout)
            if synced.get("status") == "done":
                break
        time.sleep(0.05)
    assert synced is not None, launched
    assert synced["status"] == "done", synced
    assert synced["job"]["status"] == "done", synced
    assert synced["job"]["progress"]["percent"] == 100, synced
    story = json.loads(Path(payload["production"]["story_readback_ref"]).read_text(encoding="utf-8"))
    assert story["status"] == "pass", story
    assert story["missing_required_evidence"] == [], story


def test_sync_worker_blocks_finished_worker_without_story_pr_evidence(tmp_path: Path):
    worker = tmp_path / "incomplete_worker.py"
    worker.write_text(
        "\n".join(
            [
                "import json, os, pathlib",
                "readback=pathlib.Path(os.environ['GAPP_QUEUE_ROOT']) / 'jobs' / os.environ['GAPP_JOB_ID'] / 'incomplete_worker_readback.json'",
                "readback.write_text(json.dumps({'status':'running'}), encoding='utf-8')",
                "print(json.dumps({'status':'running','readback_ref':str(readback)}), flush=True)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    payload = route_job(tmp_path, f"{sys.executable} {worker}")
    run_json("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])
    deadline = time.time() + 3
    blocked = None
    while time.time() < deadline:
        result = run_gapp("queue", "sync-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])
        if result.returncode == 2:
            blocked = json.loads(result.stdout)
            break
        time.sleep(0.05)
    assert blocked is not None, payload
    assert blocked["status"] == "blocked", blocked
    assert "worker readback" in blocked["blocker"], blocked
    board = json.loads(Path(payload["board_ref"]).read_text(encoding="utf-8"))
    assert board["jobs"][0]["status"] == "blocked", board


def test_bundled_worker_rejects_manifest_refs_outside_goal_root(tmp_path: Path):
    pool = tmp_path / "pool"
    goal_id = "goal-safe"
    goal_root = pool / "goals" / goal_id
    goal_root.mkdir(parents=True)
    outside_inventory = tmp_path / "forged_source_inventory.json"
    outside_inventory.write_text(
        json.dumps({"feature_modules": [{"module_id": "forged"}], "dart_source_count": 99, "test_file_count": 9}),
        encoding="utf-8",
    )
    (goal_root / "package_quality_verdict.json").write_text(json.dumps({"verdict": "BLOCK"}), encoding="utf-8")
    (goal_root / "canonical_production_chain.json").write_text(json.dumps({"verdict": "BLOCK"}), encoding="utf-8")
    (goal_root / "story_execution_queue.json").write_text(
        json.dumps({"records": [{"story_id": f"S{i}"} for i in range(10)]}),
        encoding="utf-8",
    )
    (goal_root / "manifest.json").write_text(
        json.dumps(
            {
                "final_lineage": {
                    "source_inventory_ref": str(outside_inventory),
                    "package_quality_verdict_ref": "package_quality_verdict.json",
                    "canonical_production_chain_ref": "canonical_production_chain.json",
                }
            }
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "skills" / "flutter-app-generator" / "gapp_gcw_worker.py"),
            "run",
            "--package-pool-root",
            str(pool),
            "--goal-id",
            goal_id,
            "--story-execution-queue",
            "story_execution_queue.json",
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "blocked", payload
    assert "source_inventory_ref is outside goal root" in payload["blocker"], payload


def test_launch_worker_is_idempotent_for_running_job(tmp_path: Path):
    marker = tmp_path / "worker-count.txt"
    worker = tmp_path / "worker.py"
    worker.write_text(
        "\n".join(
            [
                "import pathlib, sys, time",
                "p=pathlib.Path(sys.argv[1])",
                "count=int(p.read_text() or '0') if p.exists() else 0",
                "p.write_text(str(count+1), encoding='utf-8')",
                "time.sleep(0.5)",
            ]
        ) + "\n",
        encoding="utf-8",
    )
    payload = route_job(tmp_path, f"{sys.executable} {worker} {marker}")
    first = run_json("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])
    second = run_json("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    deadline = time.time() + 3
    while time.time() < deadline and (not marker.exists() or marker.read_text(encoding="utf-8") != "1"):
        time.sleep(0.05)

    assert first["launched"] is True, first
    assert second["launched"] is False, second
    assert second["already_running"] is True, second
    assert marker.read_text(encoding="utf-8") == "1"


def test_launch_worker_failure_keeps_job_blocked_with_precise_blocker(tmp_path: Path):
    payload = route_job(tmp_path, "definitely-not-a-real-gcw-worker-binary")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    job = json.loads(Path(payload["job_ref"]).read_text(encoding="utf-8"))
    failure_ref = Path(launched["worker_launch_failure_ref"])
    failure = json.loads(failure_ref.read_text(encoding="utf-8"))

    assert launched["launched"] is False, launched
    assert launched["job"]["status"] == "blocked", launched
    assert "worker process start failed" in launched["job"]["blocker"], launched
    assert job["status"] == "blocked", job
    assert failure["status"] == "blocked", failure
    assert failure["lease_label"] == "test-worker-label", failure


def test_launch_worker_refuses_unredacted_secret_argv_and_rewrites_redacted_dispatch(tmp_path: Path):
    payload = route_job(tmp_path, f"{sys.executable} -c pass")
    dispatch_ref = Path(payload["dispatch_attempt_ref"])
    dispatch = json.loads(dispatch_ref.read_text(encoding="utf-8"))
    dispatch["command"] = [
        "gcw",
        "--token",
        "supersecret123",
        "token=secretvalue",
        "password=secretvalue",
        "api_key=secretvalue",
        "Authorization: Bearer authsecretvalue",
        "authorization=Bearer authsecretvalue",
        "Bearer bearersecretvalue",
        "--github-token",
        "githubsecretvalue",
        "--access-token",
        "accesssecretvalue",
        "--github-pat",
        "ghp_ABCDEF1234567890",
        "--enterprise-pat=ghp_ZYXWVUT987654321",
    ]
    dispatch_ref.write_text(json.dumps(dispatch, indent=2), encoding="utf-8")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    dispatch_text = dispatch_ref.read_text(encoding="utf-8")
    job = json.loads(Path(payload["job_ref"]).read_text(encoding="utf-8"))

    assert launched["launched"] is False, launched
    assert "unredacted sensitive flag" in launched["job"]["blocker"], launched
    assert "supersecret123" not in result.stdout
    assert "supersecret123" not in dispatch_text
    assert "secretvalue" not in dispatch_text
    assert "authsecretvalue" not in dispatch_text
    assert "bearersecretvalue" not in dispatch_text
    assert "githubsecretvalue" not in dispatch_text
    assert "accesssecretvalue" not in dispatch_text
    assert "ghp_ABCDEF1234567890" not in dispatch_text
    assert "ghp_ZYXWVUT987654321" not in dispatch_text
    assert "[REDACTED]" in dispatch_text
    assert job["status"] == "blocked", job


def test_launch_worker_rejects_missing_job_metadata_fail_closed(tmp_path: Path):
    payload = route_job(tmp_path, f"{sys.executable} -c pass")
    job_ref = Path(payload["job_ref"])
    job = json.loads(job_ref.read_text(encoding="utf-8"))
    job.pop("job_id")
    job_ref.write_text(json.dumps(job, indent=2), encoding="utf-8")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    updated_job = json.loads(job_ref.read_text(encoding="utf-8"))
    assert launched["launched"] is False, launched
    assert "job is missing required job_id or goal_id" in launched["job"]["blocker"], launched
    assert updated_job["status"] == "blocked", updated_job


def test_bundled_gcw_worker_rejects_path_traversal_inputs(tmp_path: Path):
    worker = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp_gcw_worker.py"
    result = subprocess.run(
        [
            sys.executable,
            str(worker),
            "run",
            "--package-pool-root",
            str(tmp_path / "pool"),
            "--goal-id",
            "../../escape",
            "--story-execution-queue",
            "story_execution_queue.json",
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2, result.stderr + result.stdout
    assert "goal_id is not path-safe" in result.stdout
    assert not (tmp_path / "escape" / "worker_adapter" / "gapp_gcw_worker_readback.json").exists()

    safe_goal = tmp_path / "pool" / "goals" / "SAFE-GOAL"
    safe_goal.mkdir(parents=True)
    outside = tmp_path / "outside.json"
    outside.write_text("{}\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            str(worker),
            "run",
            "--package-pool-root",
            str(tmp_path / "pool"),
            "--goal-id",
            "SAFE-GOAL",
            "--story-execution-queue",
            str(outside),
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2, result.stderr + result.stdout
    assert "story_execution_queue is outside goal root" in result.stdout
    assert not (safe_goal / "worker_adapter" / "gapp_gcw_worker_readback.json").exists()


def test_launch_worker_rejects_unsafe_requested_job_id_without_writing_outside_queue(tmp_path: Path):
    queue_root = tmp_path / "queue"
    (queue_root / "jobs").mkdir(parents=True)
    escape_dir = tmp_path / "escape"
    escape_dir.mkdir()
    external_job = {
        "job_id": "../../escape",
        "goal_id": "goal-escape",
        "artifact_refs": {},
        "status": "blocked",
    }
    (escape_dir / "job.json").write_text(json.dumps(external_job), encoding="utf-8")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(queue_root), "../../escape")

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    assert launched["launched"] is False, launched
    assert "requested job_id is not path-safe" in launched["job"]["blocker"], launched
    assert not (escape_dir / "gate_evidence.json").exists()
    assert json.loads((escape_dir / "job.json").read_text(encoding="utf-8")) == external_job


def test_launch_worker_rejects_path_traversing_job_id_fail_closed(tmp_path: Path):
    payload = route_job(tmp_path, f"{sys.executable} -c pass")
    job_ref = Path(payload["job_ref"])
    job = json.loads(job_ref.read_text(encoding="utf-8"))
    job["job_id"] = "../../escape"
    job_ref.write_text(json.dumps(job, indent=2), encoding="utf-8")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    updated_job = json.loads(job_ref.read_text(encoding="utf-8"))
    assert launched["launched"] is False, launched
    assert "job_id does not match requested path-safe job_id" in launched["job"]["blocker"], launched
    assert updated_job["job_id"] == payload["job_id"], updated_job
    assert updated_job["status"] == "blocked", updated_job
    assert not (tmp_path / "escape" / "worker_launch.json").exists()


def test_launch_worker_rejects_malformed_artifact_refs_fail_closed(tmp_path: Path):
    payload = route_job(tmp_path, f"{sys.executable} -c pass")
    job_ref = Path(payload["job_ref"])
    job = json.loads(job_ref.read_text(encoding="utf-8"))
    job["artifact_refs"] = "not-an-object"
    job_ref.write_text(json.dumps(job, indent=2), encoding="utf-8")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    updated_job = json.loads(job_ref.read_text(encoding="utf-8"))
    assert launched["launched"] is False, launched
    assert "job artifact_refs must be an object" in launched["job"]["blocker"], launched
    assert updated_job["status"] == "blocked", updated_job


def test_launch_worker_rejects_dispatch_ref_outside_job_root(tmp_path: Path):
    payload = route_job(tmp_path, f"{sys.executable} -c pass")
    job_ref = Path(payload["job_ref"])
    job = json.loads(job_ref.read_text(encoding="utf-8"))
    external_dispatch = tmp_path / "outside-dispatch.json"
    external_dispatch.write_text(Path(payload["dispatch_attempt_ref"]).read_text(encoding="utf-8"), encoding="utf-8")
    job["artifact_refs"]["dispatch_attempt"] = str(external_dispatch)
    job_ref.write_text(json.dumps(job, indent=2), encoding="utf-8")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    updated_job = json.loads(job_ref.read_text(encoding="utf-8"))
    assert launched["launched"] is False, launched
    assert "dispatch_attempt ref is outside allowed roots" in launched["job"]["blocker"], launched
    assert updated_job["status"] == "blocked", updated_job


def test_launch_worker_rejects_story_queue_ref_outside_package_pool(tmp_path: Path):
    payload = route_job(tmp_path, f"{sys.executable} -c pass")
    job_ref = Path(payload["job_ref"])
    job = json.loads(job_ref.read_text(encoding="utf-8"))
    external_story_queue = tmp_path / "outside-story-queue.json"
    external_story_queue.write_text("{}\n", encoding="utf-8")
    job["artifact_refs"]["story_execution_queue"] = str(external_story_queue)
    job_ref.write_text(json.dumps(job, indent=2), encoding="utf-8")

    result = run_gapp("queue", "launch-worker", "--queue-root", str(tmp_path / "queue"), payload["job_id"])

    assert result.returncode == 2, result.stderr + result.stdout
    launched = json.loads(result.stdout)
    assert launched["launched"] is False, launched
    assert "story_execution_queue ref is outside allowed roots" in launched["job"]["blocker"], launched
