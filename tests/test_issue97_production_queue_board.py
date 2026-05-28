#!/usr/bin/env python3
"""Issue #97 coverage for gapp production queue and board."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_BIN = REPO_ROOT / "bin" / "gapp"


def run_gapp(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("CODEX_HOME", None)
    return subprocess.run([str(GAPP_BIN), *args], cwd=REPO_ROOT, text=True, capture_output=True, check=False, env=env)


def run_json(*args: str) -> dict:
    result = run_gapp(*args)
    assert result.returncode == 0, result.stderr + result.stdout
    return json.loads(result.stdout)


def test_queue_submit_three_jobs_stable_order_and_run_next_limit(tmp_path: Path):
    queue_root = tmp_path / "queue"
    ids = []
    for app in ["Alpha Notes", "Beta Board", "Gamma Trips"]:
        payload = run_json("queue", "submit", "--queue-root", str(queue_root), app, "--intent", f"{app} app")
        ids.append(payload["job_id"])
        assert payload["status"] == "queued", payload
        assert payload["goal_id"].startswith("goal-"), payload
        assert Path(payload["paths"]["job"]).exists(), payload

    listing = run_json("queue", "list", "--queue-root", str(queue_root))
    assert [job["job_id"] for job in listing["jobs"]] == ids

    run = run_json("queue", "run-next", "--queue-root", str(queue_root), "--limit", "1")
    assert run["ran"] == 1, run
    assert run["jobs"][0]["job_id"] == ids[0], run
    assert run["jobs"][0]["status"] == "done", run

    listing = run_json("queue", "list", "--queue-root", str(queue_root))
    assert [job["status"] for job in listing["jobs"]] == ["done", "queued", "queued"], listing


def test_queued_and_blocked_deterministic_jobs_keep_legacy_progress_denominator(tmp_path: Path):
    queue_root = tmp_path / "queue"
    status_file = tmp_path / "executors.json"
    status_file.write_text(json.dumps({"labels": {"unavailable": {"status": 429}}, "pools": {}}), encoding="utf-8")
    queued = run_json("queue", "submit", "--queue-root", str(queue_root), "Queued App")
    blocked = run_json("queue", "submit", "--queue-root", str(queue_root), "Blocked App", "--executor-label", "unavailable")

    board = run_json("board", "--queue-root", str(queue_root), "--format", "json")
    queued_job = next(job for job in board["jobs"] if job["job_id"] == queued["job_id"])
    assert queued_job["progress"]["percent"] == 20, queued_job

    run_json("queue", "run-next", "--queue-root", str(queue_root), "--executor-status-file", str(status_file), "--limit", "2")
    board = run_json("board", "--queue-root", str(queue_root), "--format", "json")
    blocked_job = next(job for job in board["jobs"] if job["job_id"] == blocked["job_id"])
    assert blocked_job["status"] == "blocked", blocked_job
    assert blocked_job["progress"]["percent"] == 20, blocked_job


def test_board_formats_progress_and_artifact_refs_from_gate_evidence(tmp_path: Path):
    queue_root = tmp_path / "queue"
    first = run_json("queue", "submit", "--queue-root", str(queue_root), "Alpha Notes")
    run_json("queue", "run-next", "--queue-root", str(queue_root), "--limit", "1")

    board = run_json("board", "--queue-root", str(queue_root), "--format", "json")
    job = board["jobs"][0]
    assert job["job_id"] == first["job_id"]
    assert job["progress"]["percent"] == 100, job
    assert job["progress"]["bar"] == "[██████████] 100%", job
    assert job["current_stage"] == "done", job
    assert job["artifact_refs"]["ledger"].endswith("ledger.jsonl"), job

    markdown = run_gapp("board", "--queue-root", str(queue_root), "--format", "markdown")
    assert markdown.returncode == 0, markdown.stderr
    assert "gapp Production Queue Board" in markdown.stdout
    assert "[██████████] 100%" in markdown.stdout
    assert first["job_id"] in markdown.stdout

    html = run_gapp("board", "--queue-root", str(queue_root), "--format", "html")
    assert html.returncode == 0, html.stderr
    assert "<table>" in html.stdout
    assert first["job_id"] in html.stdout


def test_round_robin_cursor_persists_across_run_next_invocations(tmp_path: Path):
    queue_root = tmp_path / "queue"
    status_file = tmp_path / "executors.json"
    status_file.write_text(
        json.dumps(
            {
                "labels": {"label-a": {"status": 200}, "label-b": {"status": 200}},
                "pools": {"infra-brain-pro": [{"label": "label-a"}, {"label": "label-b"}]},
            }
        ),
        encoding="utf-8",
    )
    for app in ["Alpha", "Beta", "Gamma"]:
        run_json(
            "queue",
            "submit",
            "--queue-root",
            str(queue_root),
            app,
            "--executor-pool",
            "infra-brain-pro",
            "--executor-strategy",
            "round_robin",
        )

    first = run_json("queue", "run-next", "--queue-root", str(queue_root), "--executor-status-file", str(status_file), "--limit", "1")
    second = run_json("queue", "run-next", "--queue-root", str(queue_root), "--executor-status-file", str(status_file), "--limit", "1")
    third = run_json("queue", "run-next", "--queue-root", str(queue_root), "--executor-status-file", str(status_file), "--limit", "1")

    assert first["jobs"][0]["executor"]["label"] == "label-a", first
    assert second["jobs"][0]["executor"]["label"] == "label-b", second
    assert third["jobs"][0]["executor"]["label"] == "label-a", third
    cursor = json.loads((queue_root / "cursors" / "infra-brain-pro.json").read_text(encoding="utf-8"))
    assert cursor["next_index"] == 1, cursor


def test_label_unavailable_fails_closed_without_fallback(tmp_path: Path):
    queue_root = tmp_path / "queue"
    status_file = tmp_path / "executors.json"
    status_file.write_text(json.dumps({"labels": {"unavailable": {"status": 429}}, "pools": {}}), encoding="utf-8")
    submitted = run_json("queue", "submit", "--queue-root", str(queue_root), "Blocked App", "--executor-label", "unavailable")

    run = run_json("queue", "run-next", "--queue-root", str(queue_root), "--executor-status-file", str(status_file), "--limit", "1")
    job = run["jobs"][0]
    assert job["job_id"] == submitted["job_id"], job
    assert job["status"] == "blocked", job
    assert "fail_closed" in job["blocker"], job
    assert "token" not in json.dumps(job).lower()


def test_codex_home_and_home_are_isolated_under_lease_home(tmp_path: Path):
    queue_root = tmp_path / "queue"
    submitted = run_json("queue", "submit", "--queue-root", str(queue_root), "Lease App")
    run_json("queue", "run-next", "--queue-root", str(queue_root), "--limit", "1")

    env_evidence = json.loads((queue_root / "jobs" / submitted["job_id"] / "env_evidence.json").read_text(encoding="utf-8"))
    home = Path(env_evidence["env"]["HOME"])
    codex_home = Path(env_evidence["env"]["CODEX_HOME"])
    lease_home = queue_root / "jobs" / submitted["job_id"] / "lease_home"
    assert home.is_relative_to(lease_home), env_evidence
    assert codex_home.is_relative_to(lease_home), env_evidence
    assert codex_home != Path.home() / ".codex", env_evidence
    assert env_evidence["isolation"]["codex_home_is_global"] is False, env_evidence


def test_sensitive_values_are_redacted_from_board_and_ledger(tmp_path: Path):
    queue_root = tmp_path / "queue"
    submitted = run_json("queue", "submit", "--queue-root", str(queue_root), "Leak Test", "--intent", "token=sk-test12345678 email leak@example.com")
    run_json("queue", "run-next", "--queue-root", str(queue_root), "--limit", "1")

    board = run_gapp("board", "--queue-root", str(queue_root), "--format", "json")
    ledger = (queue_root / "jobs" / submitted["job_id"] / "ledger.jsonl").read_text(encoding="utf-8")
    combined = board.stdout + ledger
    assert "sk-test12345678" not in combined
    assert "leak@example.com" not in combined
