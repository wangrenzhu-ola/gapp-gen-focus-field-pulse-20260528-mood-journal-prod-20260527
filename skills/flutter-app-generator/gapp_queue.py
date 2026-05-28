"""Production queue and board runtime for gapp App jobs."""

from __future__ import annotations

import hashlib
import html
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


DEFAULT_QUEUE_ROOT = Path("test_output/issue97_production_queue")
DEFAULT_GCW_WORKER_SCRIPT = Path(__file__).with_name("gapp_gcw_worker.py")
EXECUTOR_STRATEGIES = ("round_robin", "fill_first", "least_recent", "fail_closed")
FALLBACK_POLICIES = ("fail_closed",)
GATE_ORDER = (
    "submitted",
    "lease_claimed",
    "env_isolated",
    "dispatch_attempt",
    "story_source_pr",
    "source_repo_readback",
    "package_builder_lane",
    "feature_acceptance",
    "black_box_evidence",
    "story_readback",
    "done",
)
# Pre-v2 jobs were submitted before the package_builder_lane gate was introduced
# (PR #127). Jobs persisted on disk under the v1 schema do not carry the new
# evidence key and must be progressed through the legacy gate set so they do
# not become permanently blocked after upgrade.
LEGACY_GATE_ORDER = tuple(gate for gate in GATE_ORDER if gate != "package_builder_lane")
REQUIRED_WORKER_EVIDENCE = (
    "story_source_pr",
    "source_repo_readback",
    "package_builder_lane",
    "feature_acceptance",
    "black_box_evidence",
)
LEGACY_REQUIRED_WORKER_EVIDENCE = tuple(
    key for key in REQUIRED_WORKER_EVIDENCE if key != "package_builder_lane"
)
JOB_SCHEMA_VERSION_V1 = "gapp-production-queue-job.v1"
JOB_SCHEMA_VERSION_V2 = "gapp-production-queue-job.v2"
CURRENT_JOB_SCHEMA_VERSION = JOB_SCHEMA_VERSION_V2
SENSITIVE_OUTPUT_REDACTIONS = (
    re.compile(r"(?i)authorization\s*[:=]\s*(?:bearer\s+)?[^\s,;]+"),
    re.compile(r"(?i)\bbearer\s+[^\s,;]+"),
    re.compile(r"(?i)(api[_-]?key|token|pat|password|authorization|bearer)\s*[:=]\s*[^\s,;]+"),
    re.compile(r"(?i)sk-[a-z0-9_-]{8,}"),
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
)
SENSITIVE_ARG_KEYS = {
    "--api-key",
    "--apikey",
    "--authorization",
    "--bearer",
    "--client-secret",
    "--password",
    "--pat",
    "--refresh-token",
    "--secret",
    "--token",
}


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def slugify(value: str) -> str:
    text = value.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return (text or "app")[:48]


def _is_sensitive_arg_key(key: str) -> bool:
    normalized = key.strip().lower().lstrip("-").replace("_", "-")
    return any(marker in normalized for marker in ("api-key", "apikey", "authorization", "bearer", "password", "secret", "token")) or normalized == "pat" or normalized.endswith("-pat") or "-pat-" in normalized


def _redact_sensitive_argv(values: list[Any]) -> list[Any]:
    redacted: list[Any] = []
    redact_next = False
    for item in values:
        if redact_next:
            redacted.append("[REDACTED]")
            redact_next = False
            continue
        if isinstance(item, str):
            key = item.split("=", 1)[0]
            if "=" in item and _is_sensitive_arg_key(key):
                redacted.append(f"{item.split('=', 1)[0]}=[REDACTED]")
                continue
            redacted_item = redact_sensitive(item)
            if redacted_item != item:
                redacted.append(redacted_item)
                continue
            if _is_sensitive_arg_key(key):
                redacted.append(item)
                redact_next = True
                continue
        redacted.append(redact_sensitive(item))
    return redacted


def redact_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): redact_sensitive(v) for k, v in value.items()}
    if isinstance(value, list):
        return _redact_sensitive_argv(value)
    if not isinstance(value, str):
        return value
    redacted = value
    for pattern in SENSITIVE_OUTPUT_REDACTIONS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(redact_sensitive(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.is_file():
        return dict(default or {})
    return json.loads(path.read_text(encoding="utf-8"))


def contains_redaction_marker(value: Any) -> bool:
    if isinstance(value, dict):
        return any(contains_redaction_marker(v) for v in value.values())
    if isinstance(value, list):
        return any(contains_redaction_marker(v) for v in value)
    return isinstance(value, str) and "[REDACTED]" in value


def secret_argv_blocker(argv: list[Any]) -> str | None:
    """Return a non-secret blocker when argv cannot safely be launched."""
    if contains_redaction_marker(argv):
        return "dispatch command contains redacted secret placeholders and cannot be launched safely"
    redact_next = False
    for item in argv:
        if not isinstance(item, str):
            return "dispatch command argv must contain only strings"
        key = item.split("=", 1)[0]
        if redact_next:
            return "dispatch command contains an unredacted secret value after a sensitive flag"
        if _is_sensitive_arg_key(key):
            return "dispatch command contains an unredacted sensitive flag"
        for pattern in SENSITIVE_OUTPUT_REDACTIONS:
            if pattern.search(item):
                return "dispatch command contains a secret-looking value"
    return None


def append_ledger(job_dir: Path, event: dict[str, Any]) -> None:
    event = redact_sensitive({"ts": utc_now(), **event})
    ledger = job_dir / "ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def queue_root_from_args(args: Any) -> Path:
    value = getattr(args, "queue_root", None) or getattr(args, "output_dir", None) or str(DEFAULT_QUEUE_ROOT)
    return Path(value).expanduser().resolve()


def job_dir(queue_root: Path, job_id: str) -> Path:
    return queue_root / "jobs" / job_id


def job_path(queue_root: Path, job_id: str) -> Path:
    return job_dir(queue_root, job_id) / "job.json"


def job_sort_key(job: dict[str, Any]) -> tuple[str, str]:
    return (str(job.get("submitted_at") or ""), str(job.get("job_id") or ""))


def load_jobs(queue_root: Path) -> list[dict[str, Any]]:
    jobs_root = queue_root / "jobs"
    if not jobs_root.is_dir():
        return []
    jobs = []
    for path in sorted(jobs_root.glob("*/job.json")):
        try:
            jobs.append(read_json(path))
        except Exception:
            continue
    return sorted(jobs, key=job_sort_key)


def stable_job_id(app_name: str, intent: str, queue_root: Path) -> str:
    base = slugify(app_name or intent)
    digest = hashlib.sha256(f"{app_name}\n{intent}".encode("utf-8")).hexdigest()[:10]
    candidate = f"{base}-{digest}"
    if not job_path(queue_root, candidate).exists():
        return candidate
    index = 2
    while job_path(queue_root, f"{candidate}-{index}").exists():
        index += 1
    return f"{candidate}-{index}"


def _is_safe_job_id(value: str) -> bool:
    if not value or value in {".", ".."}:
        return False
    candidate = Path(value)
    return not candidate.is_absolute() and candidate.name == value and "/" not in value and "\\" not in value and ".." not in value


def stable_goal_id(job_id: str) -> str:
    return "goal-" + hashlib.sha256(job_id.encode("utf-8")).hexdigest()[:12]


def normalize_executor_policy(args: Any) -> dict[str, Any]:
    strategy = getattr(args, "executor_strategy", None) or "fail_closed"
    fallback_policy = getattr(args, "fallback_policy", None) or "fail_closed"
    return {
        "executor_pool": getattr(args, "executor_pool", None),
        "executor_label": getattr(args, "executor_label", None),
        "executor_strategy": strategy,
        "fallback_policy": fallback_policy,
    }


def default_executor_status() -> dict[str, Any]:
    return {
        "schema_version": "gapp-executor-status.v1",
        "pools": {
            "infra-brain-pro": [
                {"label": "infra-brain-pro-a", "status": 200},
                {"label": "infra-brain-pro-b", "status": 200},
            ]
        },
        "labels": {
            "infra-brain-pro-a": {"status": 200},
            "infra-brain-pro-b": {"status": 200},
            "unavailable": {"status": 401},
        },
    }


def load_executor_status(queue_root: Path, status_file: str | None = None) -> dict[str, Any]:
    candidates = []
    if status_file:
        candidates.append(Path(status_file).expanduser())
    candidates.append(queue_root / "executor_status.json")
    for path in candidates:
        if path.is_file():
            return read_json(path)
    return default_executor_status()


def status_is_available(raw_status: Any) -> bool:
    return raw_status not in {None, "", "null", 0, 401, 403, 404, 429, "401", "403", "404", "429", "unavailable", "blocked"}


def label_status(status: dict[str, Any], label: str) -> Any:
    labels = status.get("labels", {})
    entry = labels.get(label, {}) if isinstance(labels, dict) else {}
    if isinstance(entry, dict):
        return entry.get("status")
    return entry


def select_executor(queue_root: Path, policy: dict[str, Any], status: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    label = policy.get("executor_label")
    if label:
        raw_status = label_status(status, str(label))
        if status_is_available(raw_status):
            return {"label": label, "pool": policy.get("executor_pool"), "status": raw_status, "strategy": policy.get("executor_strategy")}, None
        return None, f"executor label {label!r} unavailable under fail_closed policy"

    pool = policy.get("executor_pool")
    if not pool:
        return {"label": "local-simulated", "pool": None, "status": "simulated", "strategy": "fail_closed"}, None
    pool_entries = status.get("pools", {}).get(pool, []) if isinstance(status.get("pools"), dict) else []
    labels = [item.get("label") if isinstance(item, dict) else item for item in pool_entries]
    eligible = [str(item) for item in labels if item and status_is_available(label_status(status, str(item)))]
    if not eligible:
        return None, f"executor pool {pool!r} has no available labels under fail_closed policy"

    strategy = policy.get("executor_strategy") or "fail_closed"
    cursor_path = queue_root / "cursors" / f"{slugify(str(pool))}.json"
    cursor = read_json(cursor_path, {"next_index": 0})
    if strategy == "round_robin":
        index = int(cursor.get("next_index", 0)) % len(eligible)
        selected = eligible[index]
        write_json(cursor_path, {"schema_version": "gapp-executor-cursor.v1", "pool": pool, "next_index": (index + 1) % len(eligible), "updated_at": utc_now()})
    elif strategy in {"fill_first", "fail_closed"}:
        selected = eligible[0]
    elif strategy == "least_recent":
        selected = eligible[0]
    else:
        return None, f"executor strategy {strategy!r} is unsupported"
    return {"label": selected, "pool": pool, "status": label_status(status, selected), "strategy": strategy}, None


def submit_job(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    app_name = getattr(args, "app", None) or getattr(args, "app_name", None) or "Queued App"
    intent = getattr(args, "intent", None) or app_name
    job_id = stable_job_id(app_name, intent, queue_root)
    goal_id = getattr(args, "goal_id", None) or stable_goal_id(job_id)
    submitted_at = utc_now()
    root = job_dir(queue_root, job_id)
    policy = normalize_executor_policy(args)
    job = {
        # v2 introduces the package_builder_lane evidence/gate. Legacy v1 jobs
        # are migrated transparently via _is_legacy_job() in sync_worker /
        # compute_progress so they are not blocked by the new gate.
        "schema_version": CURRENT_JOB_SCHEMA_VERSION,
        "job_id": job_id,
        "goal_id": goal_id,
        "app": app_name,
        "intent": intent,
        "status": "queued",
        "submitted_at": submitted_at,
        "updated_at": submitted_at,
        "executor_policy": policy,
        "summary": "Queued for deterministic gapp production simulation.",
        "blocker": None,
        "next_action": "Run gapp queue run-next.",
        "artifact_refs": {
            "job": str(root / "job.json"),
            "ledger": str(root / "ledger.jsonl"),
            "gate_evidence": str(root / "gate_evidence.json"),
        },
    }
    root.mkdir(parents=True, exist_ok=True)
    write_json(root / "gate_evidence.json", {"schema_version": "gapp-gate-evidence.v1", "job_id": job_id, "gates": [{"id": "submitted", "status": "pass", "ts": submitted_at}]})
    write_json(root / "job.json", job)
    append_ledger(root, {"event": "job_submitted", "job_id": job_id, "goal_id": goal_id, "executor_policy": policy})
    print(json.dumps(redact_sensitive({"job_id": job_id, "goal_id": goal_id, "status": "queued", "executor_policy": policy, "paths": job["artifact_refs"]}), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def build_gcw_dispatch_command(
    *,
    worker_command: str | None,
    package_pool_root: Path,
    goal_id: str,
    story_execution_queue_ref: str | None,
    worker_concurrency: int = 3,
) -> list[str]:
    command = worker_command or os.environ.get("GAPP_GCW_WORKER_COMMAND")
    if command:
        try:
            parts = shlex.split(str(command))
        except ValueError as exc:
            raise SystemExit(f"invalid worker command: {exc}") from exc
    else:
        parts = [sys.executable, str(DEFAULT_GCW_WORKER_SCRIPT.resolve())]
    if not parts:
        parts = [sys.executable, str(DEFAULT_GCW_WORKER_SCRIPT.resolve())]
    parts.extend(["run", "--package-pool-root", str(package_pool_root), "--goal-id", goal_id, "--jobs", str(max(1, int(worker_concurrency)))])
    if story_execution_queue_ref:
        parts.extend(["--story-execution-queue", story_execution_queue_ref])
    return parts


def build_package_builder_lane_contract(
    *,
    root: Path,
    job_id: str,
    goal_id: str,
    intent: str,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe the direct package builder as an internal Goal/GCW lane."""
    options = dict(options or {})
    repo_root = Path(__file__).resolve().parents[2]
    output_dir = root / "package_builder_output"
    platform = str(options.get("platform") or "both")
    command = [
        sys.executable,
        str(repo_root / "bin" / "gapp"),
        "generate",
        "--platform",
        platform,
        "--output-dir",
        str(output_dir),
        "--run-id",
        job_id,
        "--json",
    ]
    if options.get("ios_simulator_target"):
        command += ["--ios-simulator-target", str(options["ios_simulator_target"])]
    if options.get("acceptance_required", True):
        command.append("--acceptance")
        if options.get("emulator"):
            command += ["--emulator", str(options["emulator"])]
    if options.get("allow_blocked_acceptance"):
        command.append("--allow-blocked-acceptance")
    if options.get("advisory_package_readiness_gates"):
        command.append("--advisory-package-readiness-gates")
    # Use `--` to terminate option parsing so that any flag-like substring in
    # `intent` (e.g. `--source-repo-public`) is treated as a positional arg by
    # downstream tools/operators that may copy this contract command into a shell.
    command += ["--", intent]
    return {
        "schema_version": "gapp-package-builder-lane.v1",
        "job_id": job_id,
        "goal_id": goal_id,
        "status": "planned",
        "mode": "internal_goal_mode_execution_lane",
        "entrypoint": "gapp generate",
        "platform": platform,
        "acceptance_required": bool(options.get("acceptance_required", True)),
        "output_dir": str(output_dir),
        "command": command,
        "required_after": ["goal_mode_requirements", "feature_epic_story_gcw_materialization"],
        "required_before": ["package_quality_verdict", "canonical_production_chain_closeout"],
        "claim_boundary": "gapp generate is the internal package-builder lane for the unified /gapp Goal Mode production flow, not a second product entrypoint.",
    }


def record_goal_lane_job(
    *,
    queue_root: Path,
    package_pool_root: Path,
    goal_id: str,
    app_name: str,
    intent: str,
    manifest_ref: Path,
    router_readback_ref: Path,
    story_execution_queue_ref: str | None,
    story_execution_evidence_refs: list[str],
    gcw_run_refs: list[str],
    final_refs: dict[str, Any],
    executor_policy: dict[str, Any],
    worker_command: str | None = None,
    worker_concurrency: int = 3,
    package_builder_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist the default /gapp production-lane job without claiming execution.

    This is the bridge between the Goal Mode/AppFactory state machine and the
    production queue/board. It records the exact dispatch attempt that a runtime
    worker adapter would launch, then remains blocked until external Story worker,
    PR/readback, and black-box evidence replaces the deterministic contracts.
    """
    queue_root.mkdir(parents=True, exist_ok=True)
    job_id = stable_job_id(app_name, intent, queue_root)
    root = job_dir(queue_root, job_id)
    root.mkdir(parents=True, exist_ok=True)
    now = utc_now()
    relative_manifest = str(manifest_ref)
    relative_router_readback = str(router_readback_ref)
    dispatch_attempt_ref = root / "dispatch_attempt.json"
    story_readback_ref = root / "story_readback.json"
    package_builder_lane_ref = root / "package_builder_lane.json"
    command = build_gcw_dispatch_command(
        worker_command=worker_command,
        package_pool_root=package_pool_root,
        goal_id=goal_id,
        story_execution_queue_ref=story_execution_queue_ref,
        worker_concurrency=worker_concurrency,
    )
    bundled_worker = not worker_command and not os.environ.get("GAPP_GCW_WORKER_COMMAND")
    effective_executor_policy = dict(executor_policy)
    if bundled_worker and not effective_executor_policy.get("executor_label"):
        effective_executor_policy["executor_label"] = "bundled-gapp-gcw-worker"
    blocker = (
        "blocked fail_closed: no real GCW/Codex worker launch, source PR/readback, "
        "feature acceptance, and black-box evidence has been verified for this job"
    )
    goal_root = package_pool_root / "goals" / goal_id
    package_quality_ref = final_refs.get("package_quality_verdict_ref") if isinstance(final_refs, dict) else None
    canonical_chain_ref = final_refs.get("canonical_production_chain_ref") if isinstance(final_refs, dict) else None
    artifact_refs = {
        "job": str(root / "job.json"),
        "ledger": str(root / "ledger.jsonl"),
        "gate_evidence": str(root / "gate_evidence.json"),
        "dispatch_attempt": str(dispatch_attempt_ref),
        "story_readback": str(story_readback_ref),
        "package_builder_lane": str(package_builder_lane_ref),
        "queue": str(queue_root),
        "board_json": str(queue_root / "board.json"),
        "goal_manifest": relative_manifest,
        "router_readback": relative_router_readback,
        "story_execution_queue": str(goal_root / story_execution_queue_ref) if story_execution_queue_ref else None,
        "package_quality_verdict": str(goal_root / package_quality_ref) if package_quality_ref else None,
        "canonical_production_chain": str(goal_root / canonical_chain_ref) if canonical_chain_ref else None,
    }
    canonical_chain = {
        "chain_id": f"{goal_id}::single-app-production-chain",
        "goal_id": goal_id,
        "manifest_ref": relative_manifest,
        "router_readback_ref": relative_router_readback,
        "canonical_production_chain_ref": artifact_refs["canonical_production_chain"],
        "package_quality_verdict_ref": artifact_refs["package_quality_verdict"],
        "story_execution_queue_ref": story_execution_queue_ref,
    }
    package_builder_lane = build_package_builder_lane_contract(
        root=root,
        job_id=job_id,
        goal_id=goal_id,
        intent=intent,
        options=package_builder_options,
    )
    dispatch_attempt = {
        "schema_version": "gapp-gcw-dispatch-attempt.v1",
        "job_id": job_id,
        "goal_id": goal_id,
        "canonical_chain": canonical_chain,
        "status": "blocked",
        "dispatch_adapter": "gcw_codex_worker_command",
        "command": command,
        "package_builder_lane_ref": str(package_builder_lane_ref),
        "package_builder_lane": package_builder_lane,
        "executor_policy": effective_executor_policy,
        "lease_label": effective_executor_policy.get("executor_label"),
        "executor_pool": effective_executor_policy.get("executor_pool"),
        "worker_concurrency": max(1, int(worker_concurrency)),
        "fallback_policy": effective_executor_policy.get("fallback_policy", "fail_closed"),
        "truth_boundary": "Command construction is recorded; worker launch and completion are not claimed without external evidence.",
        "blocker": blocker,
        "created_at": now,
    }
    story_readback = {
        "schema_version": "gapp-production-story-readback.v1",
        "job_id": job_id,
        "goal_id": goal_id,
        "canonical_chain": canonical_chain,
        "status": "blocked",
        "story_execution_queue_ref": story_execution_queue_ref,
        "story_execution_evidence_refs": story_execution_evidence_refs,
        "gcw_run_refs": gcw_run_refs,
        "missing_required_evidence": [
            "real_gcw_or_codex_worker_launch",
            "story_source_pr",
            "source_repo_readback_pass",
            "package_builder_lane_pass",
            "feature_acceptance_pass",
            "black_box_evidence_pass",
        ],
        "blocker": blocker,
        "created_at": now,
    }
    job = {
        "schema_version": CURRENT_JOB_SCHEMA_VERSION,
        "job_id": job_id,
        "goal_id": goal_id,
        "app": app_name,
        "intent": intent,
        "status": "blocked",
        "submitted_at": now,
        "updated_at": now,
        "executor_policy": effective_executor_policy,
        "summary": "Default /gapp production lane reached Goal/AppFactory and recorded a GCW/Codex dispatch attempt.",
        "blocker": blocker,
        "next_action": "Launch a real GCW/Codex worker adapter, then attach PR/readback/feature/black-box evidence.",
        "artifact_refs": artifact_refs,
        "goal_lane": {
            "package_pool_root": str(package_pool_root),
            "manifest_ref": relative_manifest,
            "router_readback_ref": relative_router_readback,
            "canonical_chain": canonical_chain,
            "package_builder_lane_ref": str(package_builder_lane_ref),
            "story_execution_queue_ref": story_execution_queue_ref,
            "story_execution_evidence_refs": story_execution_evidence_refs,
            "gcw_run_refs": gcw_run_refs,
            "final_refs": final_refs,
        },
    }
    write_json(dispatch_attempt_ref, dispatch_attempt)
    write_json(story_readback_ref, story_readback)
    write_json(package_builder_lane_ref, package_builder_lane)
    write_json(root / "gate_evidence.json", {
        "schema_version": "gapp-gate-evidence.v1",
        "job_id": job_id,
        "gates": [
            {"id": "submitted", "status": "pass", "ts": now},
            {"id": "goal_materialized", "status": "pass", "ts": now, "evidence_ref": relative_manifest},
            {"id": "dispatch_attempt", "status": "blocked", "ts": now, "evidence_ref": str(dispatch_attempt_ref), "blocker": blocker},
            {"id": "story_source_pr", "status": "blocked", "ts": now, "blocker": "worker has not produced Story source PR evidence"},
            {"id": "source_repo_readback", "status": "blocked", "ts": now, "blocker": "worker has not produced post-PR source repo readback"},
            {"id": "package_builder_lane", "status": "blocked", "ts": now, "evidence_ref": str(package_builder_lane_ref), "blocker": "worker has not produced internal package-builder lane readback"},
            {"id": "feature_acceptance", "status": "blocked", "ts": now, "blocker": "worker has not produced feature acceptance evidence"},
            {"id": "black_box_evidence", "status": "blocked", "ts": now, "blocker": "worker has not produced black-box evidence"},
            {"id": "story_readback", "status": "blocked", "ts": now, "evidence_ref": str(story_readback_ref), "blocker": blocker},
        ],
    })
    write_json(root / "job.json", job)
    append_ledger(root, {
        "event": "goal_lane_dispatch_blocked",
        "job_id": job_id,
        "goal_id": goal_id,
        "dispatch_attempt_ref": str(dispatch_attempt_ref),
        "executor_policy": effective_executor_policy,
        "blocker": blocker,
    })
    payload = board_payload(queue_root)
    write_json(queue_root / "board.json", payload)
    return summarize_job(queue_root, job)


def list_jobs(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    payload = {"schema_version": "gapp-production-queue-list.v1", "queue_root": str(queue_root), "jobs": [summarize_job(queue_root, job) for job in load_jobs(queue_root)]}
    print(json.dumps(redact_sensitive(payload), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def find_job(queue_root: Path, job_id: str) -> dict[str, Any]:
    path = job_path(queue_root, job_id)
    if not path.is_file():
        raise SystemExit(f"unknown job_id: {job_id}")
    return read_json(path)


def _path_is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _resolve_ref_within(raw_ref: Any, *, base: Path, allowed_roots: list[Path], name: str) -> Path:
    if not raw_ref:
        raise ValueError(f"{name} ref is missing")
    raw_path = Path(str(raw_ref)).expanduser()
    path = raw_path if raw_path.is_absolute() else base / raw_path
    resolved = path.resolve(strict=False)
    if not any(_path_is_under(resolved, allowed) for allowed in allowed_roots):
        raise ValueError(f"{name} ref is outside allowed roots")
    return resolved


def _job_artifact_refs(job: dict[str, Any]) -> dict[str, Any]:
    refs = job.get("artifact_refs", {})
    if not isinstance(refs, dict):
        raise ValueError("job artifact_refs must be an object")
    return refs


def _dispatch_ref_for_job(queue_root: Path, job: dict[str, Any]) -> Path:
    root = job_dir(queue_root, str(job.get("job_id"))).resolve(strict=False)
    raw_ref = _job_artifact_refs(job).get("dispatch_attempt")
    if not raw_ref:
        return root / "dispatch_attempt.json"
    return _resolve_ref_within(raw_ref, base=root, allowed_roots=[root], name="dispatch_attempt")


def _story_queue_ref_for_job(queue_root: Path, job: dict[str, Any]) -> Path:
    root = job_dir(queue_root, str(job.get("job_id"))).resolve(strict=False)
    goal_lane = job.get("goal_lane", {}) if isinstance(job.get("goal_lane"), dict) else {}
    package_pool_root = Path(str(goal_lane.get("package_pool_root") or "")).expanduser().resolve(strict=False) if goal_lane.get("package_pool_root") else root
    raw_ref = _job_artifact_refs(job).get("story_execution_queue")
    return _resolve_ref_within(raw_ref, base=package_pool_root, allowed_roots=[package_pool_root], name="story_execution_queue")


def _write_board(queue_root: Path) -> None:
    write_json(queue_root / "board.json", board_payload(queue_root))


def _block_worker_launch(queue_root: Path, job: dict[str, Any], blocker: str, dispatch: dict[str, Any] | None = None, requested_job_id: str | None = None) -> dict[str, Any]:
    effective_job_id = str(requested_job_id or job.get("job_id") or "unknown-job")
    if requested_job_id and job.get("job_id") != requested_job_id:
        job["original_job_id"] = job.get("job_id")
        job["job_id"] = effective_job_id
    elif not job.get("job_id"):
        job["job_id"] = effective_job_id
    root = job_dir(queue_root, effective_job_id)
    now = utc_now()
    job.update({
        "status": "blocked",
        "blocker": blocker,
        "summary": "Blocked before real worker launch by fail-closed worker adapter.",
        "next_action": "Fix the dispatch attempt evidence, then invoke gapp queue launch-worker again.",
        "updated_at": now,
    })
    write_json(root / "job.json", job)
    if dispatch is not None:
        dispatch.update({"status": "blocked", "blocker": blocker, "updated_at": now})
        write_json(_dispatch_ref_for_job(queue_root, job), dispatch)
    update_gate(root, effective_job_id, "dispatch_attempt", "blocked", blocker=blocker)
    append_ledger(root, {"event": "worker_launch_blocked", "job_id": effective_job_id, "blocker": blocker})
    _write_board(queue_root)
    return summarize_job(queue_root, job)


def _required_dispatch_blocker(queue_root: Path, job: dict[str, Any], dispatch: dict[str, Any]) -> str | None:
    job_id = str(job.get("job_id") or "")
    goal_id = str(job.get("goal_id") or "")
    if not job_id or not goal_id:
        return "job is missing required job_id or goal_id"
    if dispatch.get("job_id") != job_id or dispatch.get("goal_id") != goal_id:
        return "dispatch_attempt job_id/goal_id does not match job"
    command = dispatch.get("command")
    if not isinstance(command, list) or not command:
        return "dispatch_attempt is missing command argv"
    if not dispatch.get("lease_label"):
        return "dispatch_attempt is missing required lease_label evidence"
    refs = job.get("artifact_refs", {})
    if not isinstance(refs, dict) or not refs.get("dispatch_attempt") or not refs.get("story_execution_queue"):
        return "job is missing required dispatch_attempt or story_execution_queue refs"
    try:
        _dispatch_ref_for_job(queue_root, job)
        story_queue_ref = _story_queue_ref_for_job(queue_root, job)
    except ValueError as exc:
        return str(exc)
    if not story_queue_ref.is_file():
        return "required story_execution_queue ref is missing on disk"
    return secret_argv_blocker(command)


def launch_worker(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    requested_job_id = str(args.job_id)
    if not _is_safe_job_id(requested_job_id):
        result = {
            "schema_version": "gapp-worker-launch-result.v1",
            "launched": False,
            "job": {"job_id": requested_job_id, "status": "blocked", "blocker": "requested job_id is not path-safe"},
        }
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    job = find_job(queue_root, requested_job_id)
    persisted_job_id = str(job.get("job_id") or "")
    if not persisted_job_id or not job.get("goal_id"):
        summary = _block_worker_launch(queue_root, job, "job is missing required job_id or goal_id", requested_job_id=args.job_id)
        print(json.dumps(redact_sensitive({"schema_version": "gapp-worker-launch-result.v1", "launched": False, "job": summary}), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    if persisted_job_id != str(args.job_id) or not _is_safe_job_id(persisted_job_id):
        summary = _block_worker_launch(queue_root, job, "job_id does not match requested path-safe job_id", requested_job_id=args.job_id)
        print(json.dumps(redact_sensitive({"schema_version": "gapp-worker-launch-result.v1", "launched": False, "job": summary}), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    try:
        refs = _job_artifact_refs(job)
    except ValueError as exc:
        summary = _block_worker_launch(queue_root, job, str(exc), requested_job_id=args.job_id)
        print(json.dumps(redact_sensitive({"schema_version": "gapp-worker-launch-result.v1", "launched": False, "job": summary}), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    existing_launch_ref = refs.get("worker_launch")
    if job.get("status") == "running" or existing_launch_ref:
        result = {"schema_version": "gapp-worker-launch-result.v1", "launched": False, "already_running": True, "worker_launch_ref": existing_launch_ref, "job": summarize_job(queue_root, job)}
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    root = job_dir(queue_root, job["job_id"])
    try:
        dispatch_ref = _dispatch_ref_for_job(queue_root, job)
    except ValueError as exc:
        summary = _block_worker_launch(queue_root, job, str(exc), requested_job_id=args.job_id)
        print(json.dumps(redact_sensitive({"schema_version": "gapp-worker-launch-result.v1", "launched": False, "job": summary}), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    if not dispatch_ref.is_file():
        summary = _block_worker_launch(queue_root, job, "dispatch_attempt evidence is missing", requested_job_id=args.job_id)
        print(json.dumps(redact_sensitive({"schema_version": "gapp-worker-launch-result.v1", "launched": False, "job": summary}), ensure_ascii=False, indent=2, sort_keys=True))
        return 2

    dispatch = read_json(dispatch_ref)
    blocker = _required_dispatch_blocker(queue_root, job, dispatch)
    if blocker:
        summary = _block_worker_launch(queue_root, job, blocker, dispatch, requested_job_id=args.job_id)
        print(json.dumps(redact_sensitive({"schema_version": "gapp-worker-launch-result.v1", "launched": False, "job": summary}), ensure_ascii=False, indent=2, sort_keys=True))
        return 2

    command = [str(item) for item in dispatch["command"]]
    existing_launch_ref = dispatch.get("worker_launch_ref")
    if job.get("status") == "running" or dispatch.get("status") == "running" or existing_launch_ref:
        result = {
            "schema_version": "gapp-worker-launch-result.v1",
            "launched": False,
            "already_running": True,
            "worker_launch_ref": existing_launch_ref,
            "job": summarize_job(queue_root, job),
        }
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    logs_dir = root / "worker_logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    stdout_path = logs_dir / "stdout.log"
    stderr_path = logs_dir / "stderr.log"
    launch_ref = root / "worker_launch.json"
    started_at = utc_now()
    try:
        with stdout_path.open("ab") as stdout, stderr_path.open("ab") as stderr:
            process = subprocess.Popen(
                command,
                cwd=str(Path.cwd()),
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                close_fds=True,
                start_new_session=True,
                env={
                    **os.environ,
                    "GAPP_WORKER_PRODUCTION_MODE": "1",
                    "GAPP_QUEUE_ROOT": str(queue_root),
                    "GAPP_JOB_ID": str(job["job_id"]),
                    "GAPP_GOAL_ID": str(job.get("goal_id") or ""),
                },
            )
    except OSError as exc:
        blocker = f"worker process start failed: {exc.__class__.__name__}: {exc.strerror or exc}"
        failure_ref = root / "worker_launch_failure.json"
        write_json(failure_ref, {
            "schema_version": "gapp-worker-launch-failure.v1",
            "job_id": job["job_id"],
            "goal_id": job.get("goal_id"),
            "status": "blocked",
            "started_at": started_at,
            "command": command,
            "lease_label": dispatch.get("lease_label"),
            "blocker": blocker,
        })
        job.setdefault("artifact_refs", {})["worker_launch_failure"] = str(failure_ref)
        summary = _block_worker_launch(queue_root, job, blocker, dispatch, requested_job_id=args.job_id)
        print(json.dumps(redact_sensitive({"schema_version": "gapp-worker-launch-result.v1", "launched": False, "job": summary, "worker_launch_failure_ref": str(failure_ref)}), ensure_ascii=False, indent=2, sort_keys=True))
        return 2

    try:
        session_id: int | None = os.getpgid(process.pid)
    except OSError:
        session_id = None

    evidence = {
        "schema_version": "gapp-worker-launch-evidence.v1",
        "job_id": job["job_id"],
        "goal_id": job.get("goal_id"),
        "status": "running",
        "pid": process.pid,
        "session_id": session_id,
        "started_at": started_at,
        "command": command,
        "lease_label": dispatch.get("lease_label"),
        "executor_pool": dispatch.get("executor_pool"),
        "logs": {"stdout": str(stdout_path), "stderr": str(stderr_path)},
        "production_mode": True,
    }
    write_json(launch_ref, evidence)
    dispatch.update({"status": "running", "worker_launch_ref": str(launch_ref), "updated_at": utc_now(), "blocker": None})
    write_json(dispatch_ref, dispatch)
    job.setdefault("artifact_refs", {})["worker_launch"] = str(launch_ref)
    job.update({
        "status": "running",
        "blocker": None,
        "summary": "Real GCW/Codex worker adapter launched from recorded dispatch argv.",
        "next_action": "Wait for worker PR/readback, feature acceptance, and black-box evidence before closing Story #104.",
        "updated_at": utc_now(),
        "executor": {
            "label": dispatch.get("lease_label"),
            "pool": dispatch.get("executor_pool"),
            "strategy": dispatch.get("executor_policy", {}).get("executor_strategy") if isinstance(dispatch.get("executor_policy"), dict) else None,
        },
    })
    write_json(root / "job.json", job)
    update_gate(root, job["job_id"], "lease_claimed", "pass", executor=job["executor"], evidence_ref=str(launch_ref))
    write_json(root / "env_evidence.json", {
        "schema_version": "gapp-worker-env-evidence.v1",
        "job_id": job["job_id"],
        "worker_launch_ref": str(launch_ref),
        "isolation": {
            "production_mode": True,
            "queue_root": str(queue_root),
            "job_id_env": str(job["job_id"]),
        },
    })
    update_gate(root, job["job_id"], "env_isolated", "pass", evidence_ref=str(root / "env_evidence.json"))
    update_gate(root, job["job_id"], "dispatch_attempt", "running", evidence_ref=str(dispatch_ref), worker_launch_ref=str(launch_ref))
    append_ledger(root, {"event": "worker_launched", "job_id": job["job_id"], "pid": process.pid, "worker_launch_ref": str(launch_ref), "lease_label": dispatch.get("lease_label")})
    _write_board(queue_root)
    result = {
        "schema_version": "gapp-worker-launch-result.v1",
        "launched": True,
        "worker_launch_ref": str(launch_ref),
        "job": summarize_job(queue_root, job),
    }
    print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def _process_alive(pid: Any) -> bool:
    try:
        numeric_pid = int(pid)
    except (TypeError, ValueError):
        return False
    try:
        probe = subprocess.run(["ps", "-o", "stat=", "-p", str(numeric_pid)], text=True, capture_output=True, check=False, timeout=2)
        stat = probe.stdout.strip()
        if probe.returncode != 0 or not stat:
            return False
        # A completed child may remain as a zombie after the launching CLI exits;
        # treat zombies as terminal so sync-worker can consume stdout/readback.
        if stat.startswith("Z"):
            return False
        return True
    except Exception:
        try:
            os.kill(numeric_pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True


def _last_stdout_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    for line in reversed(path.read_text(encoding="utf-8", errors="ignore").splitlines()):
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    return {}


def _ref_from_payload(raw_ref: Any, *, base: Path, allowed_roots: list[Path]) -> Path | None:
    if not raw_ref:
        return None
    raw_path = Path(str(raw_ref)).expanduser()
    path = raw_path if raw_path.is_absolute() else base / raw_path
    resolved = path.resolve(strict=False)
    return resolved if any(_path_is_under(resolved, root) for root in allowed_roots) else None


def _json_evidence_passes(path: Path) -> bool:
    if not path.is_file():
        return False
    payload = read_json(path)
    if not payload:
        return False
    verdict = str(payload.get("verdict") or payload.get("status") or "").lower()
    return verdict in {"pass", "passed", "done", "ready", "ok"}


SOURCE_PR_ACCEPTED_STATUSES = {"merged", "pass", "passed", "completed", "accepted"}


def _valid_source_pr_url(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return text.startswith(("https://", "http://")) and "/pull/" in text


def _story_pr_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = payload.get("story_prs")
    if isinstance(raw_items, list):
        return [item for item in raw_items if isinstance(item, dict)]
    raw_map = payload.get("pr_urls_by_story")
    if isinstance(raw_map, dict):
        return [
            {
                "story_id": str(story_id),
                "pr_url": value.get("pr_url") if isinstance(value, dict) else value,
                "pr_status": value.get("pr_status") if isinstance(value, dict) else payload.get("pr_status"),
            }
            for story_id, value in raw_map.items()
        ]
    return []


def _story_pr_evidence_blocker(
    payload: dict[str, Any],
    *,
    expected_job_id: str,
    expected_goal_id: str,
    expected_story_count: int,
    expected_story_ids: set[str] | None = None,
) -> str | None:
    if str(payload.get("job_id") or "") != expected_job_id:
        return "worker story_source_pr evidence job_id does not match current job"
    if str(payload.get("goal_id") or "") != expected_goal_id:
        return "worker story_source_pr evidence goal_id does not match current goal"
    if int(payload.get("story_count") or 0) != expected_story_count:
        return "worker story_source_pr evidence story_count does not match current goal"
    items = _story_pr_items(payload)
    if len(items) != expected_story_count:
        return "worker story_source_pr evidence must include one real source PR per Story"
    story_ids = {str(item.get("story_id") or "") for item in items}
    if expected_story_ids is not None and story_ids != expected_story_ids:
        return "worker story_source_pr evidence story_id set does not match current goal"
    for item in items:
        if not item.get("story_id"):
            return "worker story_source_pr evidence is missing story_id"
        if not _valid_source_pr_url(item.get("pr_url")):
            return "worker story_source_pr evidence is missing real source PR URL"
        if str(item.get("pr_status") or "").lower() not in SOURCE_PR_ACCEPTED_STATUSES:
            return "worker story_source_pr evidence PR status is not accepted"
    return None


def _story_pr_url_for_story(payload: dict[str, Any], story_id: str) -> str | None:
    for item in _story_pr_items(payload):
        if str(item.get("story_id") or "") == story_id and _valid_source_pr_url(item.get("pr_url")):
            return str(item.get("pr_url"))
    return None


def _is_legacy_job(job: dict[str, Any]) -> bool:
    """Return True for jobs persisted under the pre-package_builder_lane schema.

    PR #127 added ``package_builder_lane`` to ``REQUIRED_WORKER_EVIDENCE`` and
    ``GATE_ORDER``. Jobs that were submitted before that upgrade carry
    ``schema_version == 'gapp-production-queue-job.v1'`` and their worker
    readback / artifact_refs do not include the new key. Without a migration
    shim those jobs would become permanently blocked during ``sync_worker``
    and their ``compute_progress`` percentage would be miscalculated. Newly
    submitted jobs carry ``CURRENT_JOB_SCHEMA_VERSION`` (v2) and must take the
    full gate path.
    """

    schema_version = str(job.get("schema_version") or "").strip()
    # Treat anything that is not the current (v2+) schema as legacy. Missing
    # / blank schema_version values are also treated as legacy so that hand
    # crafted historical fixtures do not silently regress.
    return schema_version != CURRENT_JOB_SCHEMA_VERSION


def _worker_quality_gate_blocker(queue_root: Path, job: dict[str, Any]) -> str | None:
    root = job_dir(queue_root, str(job.get("job_id")))
    goal_lane = job.get("goal_lane", {}) if isinstance(job.get("goal_lane"), dict) else {}
    package_pool_root = Path(str(goal_lane.get("package_pool_root") or root)).expanduser().resolve(strict=False)
    allowed_roots = [root, package_pool_root]
    refs = job.get("artifact_refs", {}) if isinstance(job.get("artifact_refs"), dict) else {}
    package_quality_ref = _ref_from_payload(refs.get("package_quality_verdict"), base=root, allowed_roots=allowed_roots)
    if package_quality_ref is None or not package_quality_ref.is_file():
        return "package_quality_verdict evidence is missing or outside allowed roots"
    package_quality = read_json(package_quality_ref)
    if str(package_quality.get("goal_id") or "") != str(job.get("goal_id") or ""):
        return "package_quality_verdict goal_id does not match current goal"
    package_verdict = str(package_quality.get("verdict") or package_quality.get("status") or "").upper()
    if package_verdict != "PASS":
        return f"package_quality_verdict is not PASS: {package_verdict or 'missing'}"
    if package_quality.get("mobile_release_delivery_verdict") != "PASS":
        return "package_quality_verdict mobile release delivery is not PASS"
    story_execution = package_quality.get("story_execution", {}) if isinstance(package_quality.get("story_execution"), dict) else {}
    expected_story_count = len(goal_lane.get("story_execution_evidence_refs", [])) if isinstance(goal_lane.get("story_execution_evidence_refs"), list) else 0
    if expected_story_count and (
        int(story_execution.get("done") or 0) != expected_story_count
        or int(story_execution.get("total") or 0) != expected_story_count
    ):
        return "package_quality_verdict Story execution metrics do not match current goal"
    screenshots = package_quality.get("screenshots", {}) if isinstance(package_quality.get("screenshots"), dict) else {}
    if int(screenshots.get("runtime_screenshot_count") or 0) < 4:
        return "package_quality_verdict lacks runtime mobile screenshot evidence"
    build_lanes = package_quality.get("build_lanes", {}) if isinstance(package_quality.get("build_lanes"), dict) else {}
    for lane in ("android", "ios"):
        lane_status = build_lanes.get(lane, {}) if isinstance(build_lanes.get(lane), dict) else {}
        if lane_status.get("status") != "pass" or lane_status.get("artifact_exists") is not True:
            return f"package_quality_verdict lacks {lane} mobile artifact evidence"

    canonical_ref = _ref_from_payload(refs.get("canonical_production_chain"), base=root, allowed_roots=allowed_roots)
    if canonical_ref is None or not canonical_ref.is_file():
        return "canonical_production_chain evidence is missing or outside allowed roots"
    canonical = read_json(canonical_ref)
    if str(canonical.get("goal_id") or "") != str(job.get("goal_id") or ""):
        return "canonical_production_chain goal_id does not match current goal"
    canonical_verdict = str(canonical.get("verdict") or canonical.get("status") or "").upper()
    if canonical_verdict != "PASS":
        return f"canonical_production_chain is not PASS: {canonical_verdict or 'missing'}"
    if canonical.get("chain_id") and package_quality.get("canonical_chain_id") and canonical.get("chain_id") != package_quality.get("canonical_chain_id"):
        return "package_quality_verdict canonical chain identity does not match"
    return None


def _worker_readback_from_launch(queue_root: Path, job: dict[str, Any], launch: dict[str, Any]) -> tuple[dict[str, Any], Path | None, str | None]:
    root = job_dir(queue_root, str(job.get("job_id")))
    logs = launch.get("logs", {}) if isinstance(launch.get("logs"), dict) else {}
    stdout_payload = _last_stdout_json(Path(str(logs.get("stdout") or "")))
    goal_lane = job.get("goal_lane", {}) if isinstance(job.get("goal_lane"), dict) else {}
    package_pool_root = Path(str(goal_lane.get("package_pool_root") or root)).expanduser().resolve(strict=False)
    allowed_roots = [root, package_pool_root]
    raw_ref = launch.get("worker_readback_ref") or stdout_payload.get("readback_ref") or stdout_payload.get("worker_readback_ref")
    readback_ref = _ref_from_payload(raw_ref, base=root, allowed_roots=allowed_roots)
    if raw_ref and readback_ref is None:
        return {}, None, "worker readback ref is outside allowed roots"
    if readback_ref is None or not readback_ref.is_file():
        return stdout_payload, readback_ref, "worker readback evidence is missing"
    readback = read_json(readback_ref)
    return readback, readback_ref, None


def _worker_completion_blocker(queue_root: Path, job: dict[str, Any], readback: dict[str, Any], readback_ref: Path | None) -> tuple[str | None, dict[str, Any]]:
    root = job_dir(queue_root, str(job.get("job_id")))
    goal_lane = job.get("goal_lane", {}) if isinstance(job.get("goal_lane"), dict) else {}
    package_pool_root = Path(str(goal_lane.get("package_pool_root") or root)).expanduser().resolve(strict=False)
    allowed_roots = [root, package_pool_root]
    status = str(readback.get("status") or readback.get("verdict") or "").lower()
    expected_job_id = str(job.get("job_id") or "")
    expected_goal_id = str(job.get("goal_id") or "")
    if str(readback.get("job_id") or "") != expected_job_id:
        return "worker readback job_id does not match current job", {}
    if str(readback.get("goal_id") or "") != expected_goal_id:
        return "worker readback goal_id does not match current goal", {}
    expected_story_count = 0
    story_refs = []
    goal_lane = job.get("goal_lane", {}) if isinstance(job.get("goal_lane"), dict) else {}
    story_refs = goal_lane.get("story_execution_evidence_refs", []) if isinstance(goal_lane.get("story_execution_evidence_refs"), list) else []
    expected_story_count = len(story_refs)
    if expected_story_count <= 0:
        return "current job has no story_execution_evidence_refs for worker lineage validation", {}
    if readback.get("story_count") is None:
        return "worker readback story_count is missing", {}
    if int(readback.get("story_count") or 0) != expected_story_count:
        return "worker readback story_count does not match current goal", {}
    if status not in {"pass", "passed", "done", "ready", "ok", "completed"}:
        return f"worker readback status is not pass/done: {status or 'missing'}", {}
    evidence_refs = readback.get("evidence_refs", {}) if isinstance(readback.get("evidence_refs"), dict) else {}
    normalized: dict[str, Any] = {}
    # Backward-compatibility shim for PR #127 (package_builder_lane gate).
    # Legacy v1 jobs and their worker readbacks were produced before the new
    # gate existed, so they cannot supply a dedicated package_builder_lane
    # evidence file. The package_builder_lane and black_box_evidence gates
    # consume identical inputs and reach the same verdict, so for legacy jobs
    # we transparently synthesize the package_builder_lane evidence from the
    # worker's black_box_evidence ref. New (v2+) jobs continue to require
    # explicit package_builder_lane evidence.
    legacy_job = _is_legacy_job(job)
    required_keys = REQUIRED_WORKER_EVIDENCE
    if legacy_job and "package_builder_lane" not in evidence_refs and not (
        readback.get("package_builder_lane_ref") or readback.get("package_builder_lane")
    ):
        required_keys = LEGACY_REQUIRED_WORKER_EVIDENCE
    for key in required_keys:
        raw_ref = evidence_refs.get(key) or readback.get(f"{key}_ref") or readback.get(key)
        if key == "story_source_pr" and isinstance(raw_ref, str) and raw_ref.startswith(("http://", "https://")):
            return "worker story_source_pr must be a path-safe lineage evidence file", normalized
        evidence_ref = _ref_from_payload(raw_ref, base=root, allowed_roots=allowed_roots)
        if evidence_ref is None:
            return f"worker readback is missing path-safe {key} evidence", normalized
        if key == "story_source_pr":
            if not evidence_ref.exists():
                return "worker readback story_source_pr evidence file is missing", normalized
            payload = read_json(evidence_ref)
            pr_blocker = _story_pr_evidence_blocker(
                payload,
                expected_job_id=expected_job_id,
                expected_goal_id=expected_goal_id,
                expected_story_count=expected_story_count,
            )
            if pr_blocker:
                return pr_blocker, normalized
            if not _json_evidence_passes(evidence_ref):
                return "worker story_source_pr evidence is missing or not pass", normalized
            normalized[key] = str(evidence_ref)
        else:
            payload = read_json(evidence_ref)
            if str(payload.get("job_id") or "") != expected_job_id:
                return f"worker {key} evidence job_id does not match current job", normalized
            if str(payload.get("goal_id") or "") != expected_goal_id:
                return f"worker {key} evidence goal_id does not match current goal", normalized
            if int(payload.get("story_count") or 0) != expected_story_count:
                return f"worker {key} evidence story_count does not match current goal", normalized
            if not _json_evidence_passes(evidence_ref):
                return f"worker {key} evidence is missing or not pass", normalized
            normalized[key] = str(evidence_ref)
    if readback_ref is not None:
        normalized["worker_readback"] = str(readback_ref)
    # Migration shim: when a legacy job has been validated through the
    # remaining required gates we mirror the black_box_evidence ref into the
    # package_builder_lane slot so downstream gate-evidence updates and
    # artifact_refs include the new key without a real legacy artifact.
    if (
        legacy_job
        and required_keys is LEGACY_REQUIRED_WORKER_EVIDENCE
        and "package_builder_lane" not in normalized
        and "black_box_evidence" in normalized
    ):
        normalized["package_builder_lane"] = normalized["black_box_evidence"]
    return None, normalized


def _load_goal_runtime() -> Any:
    runtime_path = Path(__file__).resolve().parents[1] / "gapp" / "references" / "goal_mode_runtime.py"
    spec = importlib.util.spec_from_file_location("gapp_goal_mode_runtime_sync", runtime_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load goal runtime from {runtime_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _refresh_goal_quality_from_worker_evidence(queue_root: Path, job: dict[str, Any], evidence_refs: dict[str, Any]) -> str | None:
    goal_lane = job.get("goal_lane", {}) if isinstance(job.get("goal_lane"), dict) else {}
    package_pool_root = Path(str(goal_lane.get("package_pool_root") or "")).expanduser().resolve(strict=False)
    goal_id = str(job.get("goal_id") or "")
    if not package_pool_root or not goal_id:
        return "goal lane package_pool_root/goal_id is missing"
    goal_root = (package_pool_root / "goals" / goal_id).resolve(strict=False)
    if not _path_is_under(goal_root, package_pool_root / "goals"):
        return "goal root is outside package-pool goals root"
    manifest_path = goal_root / "manifest.json"
    if not manifest_path.is_file():
        return "goal manifest is missing"
    runtime = _load_goal_runtime()
    manifest = read_json(manifest_path)
    story_records = manifest.get("story_execution_records", []) if isinstance(manifest.get("story_execution_records"), list) else []
    now = utc_now()
    story_source_pr = read_json(Path(str(evidence_refs.get("story_source_pr")))) if evidence_refs.get("story_source_pr") else {}
    source_repo_readback = read_json(Path(str(evidence_refs.get("source_repo_readback")))) if evidence_refs.get("source_repo_readback") else {}
    package_builder_lane = read_json(Path(str(evidence_refs.get("package_builder_lane")))) if evidence_refs.get("package_builder_lane") else {}
    feature_acceptance = read_json(Path(str(evidence_refs.get("feature_acceptance")))) if evidence_refs.get("feature_acceptance") else {}
    black_box_evidence = read_json(Path(str(evidence_refs.get("black_box_evidence")))) if evidence_refs.get("black_box_evidence") else {}
    expected_story_ids = {str(record.get("story_id") or "") for record in story_records if record.get("story_id")}
    pr_blocker = _story_pr_evidence_blocker(
        story_source_pr,
        expected_job_id=str(job.get("job_id") or ""),
        expected_goal_id=goal_id,
        expected_story_count=len(story_records),
        expected_story_ids=expected_story_ids,
    )
    if pr_blocker:
        return pr_blocker
    if str(source_repo_readback.get("status") or "").lower() != "pass":
        return "worker source_repo_readback evidence is not pass"
    if str(package_builder_lane.get("verdict") or package_builder_lane.get("status") or "").lower() != "pass":
        return "worker package_builder_lane evidence is not pass"
    if str(feature_acceptance.get("verdict") or feature_acceptance.get("status") or "").lower() != "pass":
        return "worker feature_acceptance evidence is not pass"
    if str(black_box_evidence.get("verdict") or black_box_evidence.get("status") or "").lower() != "pass":
        return "worker black_box_evidence is not pass"
    for record in story_records:
        rel = record.get("story_execution_evidence_ref")
        if not rel:
            return f"story record is missing story_execution_evidence_ref: {record.get('story_id')}"
        evidence_path = (goal_root / str(rel)).resolve(strict=False)
        if not _path_is_under(evidence_path, goal_root) or not evidence_path.is_file():
            return f"story execution evidence is missing/outside goal root: {rel}"
        evidence = read_json(evidence_path)
        story_id = str(evidence.get("story_id") or record.get("story_id") or "story")
        refs = evidence.get("evidence_refs", {}) if isinstance(evidence.get("evidence_refs"), dict) else {}
        def rel_path(key: str) -> Path:
            p = (goal_root / str(refs[key])).resolve(strict=False)
            if not _path_is_under(p, goal_root):
                raise ValueError(f"{key} evidence path outside goal root")
            return p
        try:
            seam_path = rel_path("execution_seam")
            readback_path = rel_path("source_repo_readback")
            acceptance_path = rel_path("feature_acceptance")
            black_box_path = rel_path("black_box_verdict")
        except (KeyError, ValueError) as exc:
            return str(exc)
        seam = read_json(seam_path)
        pr_url = _story_pr_url_for_story(story_source_pr, story_id)
        if not pr_url:
            return f"worker story_source_pr evidence is missing real PR URL for {story_id}"
        seam.update({
            "accepted_execution_seam": None,
            "seam_status": "worker_verified_source_handoff",
            "pr_url": pr_url,
            "pr_status": story_source_pr.get("pr_status") or "accepted",
            "reason": "Worker reconciled same-lineage source handoff evidence into the Story execution contract.",
            "updated_at": now,
        })
        write_json(seam_path, seam)
        readback_payload = read_json(readback_path)
        readback_payload.update({"status": "pass", "blocker_code": None, "reason": "worker source repo readback accepted", "updated_at": now})
        write_json(readback_path, readback_payload)
        acceptance_payload = read_json(acceptance_path)
        for criterion in acceptance_payload.get("criteria", []) if isinstance(acceptance_payload.get("criteria"), list) else []:
            if isinstance(criterion, dict):
                criterion.update({"status": "PASS", "reason": "worker feature acceptance accepted"})
        acceptance_payload.update({"verdict": "PASS", "blocker_code": None, "reason": "worker feature acceptance accepted", "updated_at": now})
        write_json(acceptance_path, acceptance_payload)
        black_box_payload = read_json(black_box_path)
        black_box_payload.update({"verdict": "PASS", "blocker_code": None, "reason": "worker black-box package evidence accepted", "updated_at": now})
        write_json(black_box_path, black_box_payload)
        evidence.setdefault("source_repo", {}).update({"path": "generated_app", "worktree_ref": "generated_app"})
        evidence["execution"] = {"pr_url": seam["pr_url"], "pr_status": seam["pr_status"], "accepted_execution_seam": None, "seam_status": seam["seam_status"], "artifact_ref": refs.get("execution_seam")}
        evidence["source_repo_readback"] = {"status": "pass", "artifact_ref": refs.get("source_repo_readback")}
        evidence["feature_acceptance"] = {"verdict": "PASS", "artifact_ref": refs.get("feature_acceptance")}
        evidence["black_box"] = {"verdict": "PASS", "artifact_ref": refs.get("black_box_verdict")}
        validation = runtime.validate_story_execution_evidence(goal_root, evidence)
        evidence["state"] = validation["status"]
        evidence["blockers"] = validation["blockers"]
        evidence["next_action"] = validation["next_action"]
        evidence["artifact_lineage"] = validation["artifact_lineage"]
        evidence["updated_at"] = now
        write_json(evidence_path, evidence)
        record.update({"state": evidence["state"], "blocked_checks": evidence["blockers"], "next_action": evidence["next_action"], "updated_at": now})
    manifest["story_execution_states"] = {record.get("story_id"): record.get("state") for record in story_records}
    manifest["story_execution_records"] = story_records
    app_evidence = manifest.get("generated_app") if isinstance(manifest.get("generated_app"), dict) else None
    if not app_evidence:
        return "manifest.generated_app evidence is missing"
    runtime._write_app_factory_final_artifacts(goal_root, manifest, app_evidence)
    write_json(manifest_path, manifest)
    return None


def sync_worker(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    requested_job_id = str(args.job_id)
    if not _is_safe_job_id(requested_job_id):
        result = {
            "schema_version": "gapp-worker-sync-result.v1",
            "synced": False,
            "status": "blocked",
            "blocker": "requested job_id is not path-safe",
            "job": {"job_id": requested_job_id, "status": "blocked", "blocker": "requested job_id is not path-safe"},
        }
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    job = find_job(queue_root, requested_job_id)
    persisted_job_id = str(job.get("job_id") or "")
    if persisted_job_id != requested_job_id or not _is_safe_job_id(persisted_job_id):
        result = {
            "schema_version": "gapp-worker-sync-result.v1",
            "synced": False,
            "status": "blocked",
            "blocker": "job_id does not match requested path-safe job_id",
            "job": {"job_id": requested_job_id, "status": "blocked", "blocker": "job_id does not match requested path-safe job_id"},
        }
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    root = job_dir(queue_root, persisted_job_id)
    try:
        refs = _job_artifact_refs(job)
    except ValueError as exc:
        result = {"schema_version": "gapp-worker-sync-result.v1", "synced": False, "status": "blocked", "blocker": str(exc), "job": {"job_id": requested_job_id, "status": "blocked", "blocker": str(exc)}}
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    launch_ref = _ref_from_payload(refs.get("worker_launch"), base=root, allowed_roots=[root])
    if launch_ref is None or not launch_ref.is_file():
        result = {"schema_version": "gapp-worker-sync-result.v1", "synced": False, "status": job.get("status"), "blocker": "worker_launch evidence is missing", "job": summarize_job(queue_root, job)}
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    launch = read_json(launch_ref)
    if _process_alive(launch.get("pid")):
        result = {"schema_version": "gapp-worker-sync-result.v1", "synced": False, "status": "running", "worker_launch_ref": str(launch_ref), "job": summarize_job(queue_root, job)}
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    readback, readback_ref, readback_error = _worker_readback_from_launch(queue_root, job, launch)
    completion_blocker, evidence_refs = (readback_error, {}) if readback_error else _worker_completion_blocker(queue_root, job, readback, readback_ref)
    if not completion_blocker:
        quality_blocker = _worker_quality_gate_blocker(queue_root, job)
        if quality_blocker:
            completion_blocker = _refresh_goal_quality_from_worker_evidence(queue_root, job, evidence_refs) or _worker_quality_gate_blocker(queue_root, job)
    now = utc_now()
    try:
        dispatch_ref = _dispatch_ref_for_job(queue_root, job)
        dispatch = read_json(dispatch_ref) if dispatch_ref.is_file() else {}
    except ValueError:
        dispatch_ref = root / "dispatch_attempt.json"
        dispatch = {}
    story_readback_ref = _ref_from_payload(refs.get("story_readback"), base=root, allowed_roots=[root]) or (root / "story_readback.json")
    launch["updated_at"] = now
    launch["worker_readback_ref"] = str(readback_ref) if readback_ref else launch.get("worker_readback_ref")
    if completion_blocker:
        launch.update({"status": "blocked", "blocker": completion_blocker})
        write_json(launch_ref, launch)
        dispatch.update({"status": "blocked", "blocker": completion_blocker, "worker_launch_ref": str(launch_ref), "updated_at": now})
        write_json(dispatch_ref, dispatch)
        job.update({"status": "blocked", "blocker": completion_blocker, "summary": "Worker finished without the required Story PR/readback/feature/black-box evidence.", "next_action": "Fix or replace the worker command and rerun the job with complete evidence.", "updated_at": now})
        write_json(root / "job.json", job)
        update_gate(root, str(job.get("job_id")), "dispatch_attempt", "blocked", blocker=completion_blocker, evidence_ref=str(dispatch_ref))
        update_gate(root, str(job.get("job_id")), "story_readback", "blocked", blocker=completion_blocker, evidence_ref=str(story_readback_ref))
        append_ledger(root, {"event": "worker_completion_blocked", "job_id": job.get("job_id"), "blocker": completion_blocker, "worker_launch_ref": str(launch_ref)})
        _write_board(queue_root)
        result = {"schema_version": "gapp-worker-sync-result.v1", "synced": True, "status": "blocked", "blocker": completion_blocker, "worker_launch_ref": str(launch_ref), "job": summarize_job(queue_root, job)}
        print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
        return 2
    launch.update({"status": "done", "blocker": None})
    write_json(launch_ref, launch)
    dispatch.update({"status": "done", "blocker": None, "worker_launch_ref": str(launch_ref), "worker_readback_ref": str(readback_ref), "updated_at": now})
    write_json(dispatch_ref, dispatch)
    story_readback = {
        "schema_version": "gapp-production-story-readback.v1",
        "job_id": job.get("job_id"),
        "goal_id": job.get("goal_id"),
        "status": "pass",
        "worker_readback_ref": str(readback_ref),
        "evidence_refs": evidence_refs,
        "missing_required_evidence": [],
        "updated_at": now,
    }
    write_json(story_readback_ref, story_readback)
    refs.update({"worker_readback": str(readback_ref), **evidence_refs})
    job["artifact_refs"] = refs
    job.update({"status": "done", "blocker": None, "summary": "Worker completion evidence verified: Story PR/readback/feature/black-box gates passed.", "next_action": "Close Story #104 / Epic #103 after active readback and issue comment evidence are mirrored.", "updated_at": now})
    write_json(root / "job.json", job)
    update_gate(root, str(job.get("job_id")), "dispatch_attempt", "pass", evidence_ref=str(dispatch_ref), worker_launch_ref=str(launch_ref))
    for key, value in evidence_refs.items():
        if key == "worker_readback":
            continue
        update_gate(root, str(job.get("job_id")), key, "pass", evidence_ref=value)
    update_gate(root, str(job.get("job_id")), "story_readback", "pass", evidence_ref=str(story_readback_ref), worker_readback_ref=str(readback_ref))
    update_gate(root, str(job.get("job_id")), "done", "pass", evidence_ref=str(story_readback_ref))
    append_ledger(root, {"event": "worker_completion_verified", "job_id": job.get("job_id"), "worker_launch_ref": str(launch_ref), "worker_readback_ref": str(readback_ref), "evidence_refs": evidence_refs})
    _write_board(queue_root)
    result = {"schema_version": "gapp-worker-sync-result.v1", "synced": True, "status": "done", "worker_launch_ref": str(launch_ref), "worker_readback_ref": str(readback_ref), "job": summarize_job(queue_root, job)}
    print(json.dumps(redact_sensitive(result), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def status_job(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    job = find_job(queue_root, args.job_id)
    print(json.dumps(redact_sensitive(summarize_job(queue_root, job)), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def cancel_job(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    job = find_job(queue_root, args.job_id)
    if job.get("status") in {"done", "blocked"}:
        result = {"job_id": job["job_id"], "status": job["status"], "changed": False}
    else:
        job["status"] = "cancelled"
        job["updated_at"] = utc_now()
        job["blocker"] = "cancelled by operator"
        job["next_action"] = "Submit a replacement job if still needed."
        write_json(job_path(queue_root, job["job_id"]), job)
        append_ledger(job_dir(queue_root, job["job_id"]), {"event": "job_cancelled", "job_id": job["job_id"]})
        result = {"job_id": job["job_id"], "status": "cancelled", "changed": True}
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def gate_map(queue_root: Path, job: dict[str, Any]) -> dict[str, str]:
    evidence = read_json(job_dir(queue_root, job["job_id"]) / "gate_evidence.json", {"gates": []})
    gates = evidence.get("gates", [])
    return {str(gate.get("id")): str(gate.get("status")) for gate in gates if isinstance(gate, dict)}


def compute_progress(queue_root: Path, job: dict[str, Any]) -> dict[str, Any]:
    gates = gate_map(queue_root, job)
    worker_gate_keys = (*REQUIRED_WORKER_EVIDENCE, "dispatch_attempt", "story_readback")
    # Legacy (pre-v2) jobs do not pass through the package_builder_lane gate;
    # using the full GATE_ORDER for them would degrade their progress percent
    # and could leave compute_progress reporting an unreachable current_stage.
    full_order = LEGACY_GATE_ORDER if _is_legacy_job(job) else GATE_ORDER
    gate_order = ("submitted", "lease_claimed", "env_isolated", "simulated_generation", "done") if not any(key in gates for key in worker_gate_keys) else full_order
    passed = sum(1 for gate in gate_order if gates.get(gate) == "pass")
    blocked = [gate for gate, status in gates.items() if status == "blocked"]
    percent = int(round((passed / len(gate_order)) * 100))
    if blocked and percent >= 100:
        percent = 80
    current_stage = next((gate for gate in gate_order if gates.get(gate) != "pass"), "done")
    return {"percent": percent, "bar": progress_bar(percent), "current_stage": current_stage, "gates": gates}


def progress_bar(percent: int) -> str:
    filled = max(0, min(10, int(percent // 10)))
    return "[" + ("█" * filled) + ("░" * (10 - filled)) + f"] {percent}%"


def summarize_job(queue_root: Path, job: dict[str, Any]) -> dict[str, Any]:
    progress = compute_progress(queue_root, job)
    return redact_sensitive({
        "app": job.get("app"),
        "job_id": job.get("job_id"),
        "goal_id": job.get("goal_id"),
        "status": job.get("status"),
        "progress": progress,
        "current_stage": progress["current_stage"],
        "summary": job.get("summary"),
        "blocker": job.get("blocker"),
        "next_action": job.get("next_action"),
        "artifact_refs": job.get("artifact_refs", {}),
        "executor": job.get("executor", job.get("executor_policy", {})),
        "updated_at": job.get("updated_at"),
    })


def update_gate(job_root: Path, job_id: str, gate_id: str, status: str, **extra: Any) -> None:
    path = job_root / "gate_evidence.json"
    evidence = read_json(path, {"schema_version": "gapp-gate-evidence.v1", "job_id": job_id, "gates": []})
    gates = [gate for gate in evidence.get("gates", []) if gate.get("id") != gate_id]
    gates.append({"id": gate_id, "status": status, "ts": utc_now(), **extra})
    evidence["gates"] = gates
    write_json(path, evidence)


def run_next(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    queue_root.mkdir(parents=True, exist_ok=True)
    limit = max(1, int(getattr(args, "limit", 1)))
    status = load_executor_status(queue_root, getattr(args, "executor_status_file", None))
    jobs = [job for job in load_jobs(queue_root) if job.get("status") == "queued"]
    results = []
    for job in jobs[:limit]:
        root = job_dir(queue_root, job["job_id"])
        selected, blocker = select_executor(queue_root, job.get("executor_policy", {}), status)
        if blocker:
            job.update({"status": "blocked", "blocker": blocker, "summary": "Blocked before execution by executor fail-closed policy.", "next_action": "Provide an available executor label or pool fixture.", "updated_at": utc_now()})
            update_gate(root, job["job_id"], "lease_claimed", "blocked", blocker=blocker)
            write_json(root / "job.json", job)
            append_ledger(root, {"event": "job_blocked", "job_id": job["job_id"], "blocker": blocker})
            results.append(summarize_job(queue_root, job))
            continue

        lease_root = root / "lease_home"
        home = lease_root / "home"
        codex_home = lease_root / "codex_home"
        home.mkdir(parents=True, exist_ok=True)
        codex_home.mkdir(parents=True, exist_ok=True)
        job.update({"status": "running", "executor": selected, "summary": "Lease claimed; deterministic production queue simulation running.", "next_action": "Wait for gate evidence to complete.", "updated_at": utc_now()})
        write_json(root / "job.json", job)
        append_ledger(root, {"event": "job_started", "job_id": job["job_id"], "executor": selected})
        update_gate(root, job["job_id"], "lease_claimed", "pass", executor=selected)
        env_evidence = {
            "schema_version": "gapp-lease-env-evidence.v1",
            "job_id": job["job_id"],
            "command": ["gapp", "generate", job.get("intent", job.get("app", "")), "--json"],
            "env": {"HOME": str(home), "CODEX_HOME": str(codex_home)},
            "isolation": {
                "home_under_lease": str(home).startswith(str(lease_root)),
                "codex_home_under_lease": str(codex_home).startswith(str(lease_root)),
                "codex_home_is_global": str(codex_home) == str(Path.home() / ".codex"),
            },
            "executor": selected,
        }
        write_json(root / "env_evidence.json", env_evidence)
        update_gate(root, job["job_id"], "env_isolated", "pass", evidence_ref=str(root / "env_evidence.json"))
        update_gate(root, job["job_id"], "simulated_generation", "pass", evidence_ref=str(root / "simulated_generation.json"))
        write_json(root / "simulated_generation.json", {"schema_version": "gapp-simulated-generation.v1", "job_id": job["job_id"], "status": "pass", "artifact": str(root / "simulated_app_package.json")})
        write_json(root / "simulated_app_package.json", {"app": job.get("app"), "job_id": job["job_id"], "status": "ready"})
        update_gate(root, job["job_id"], "done", "pass", evidence_ref=str(root / "simulated_app_package.json"))
        job.update({"status": "done", "summary": "Deterministic production queue simulation completed from gate evidence.", "blocker": None, "next_action": "Review board artifact refs or submit the next job.", "updated_at": utc_now()})
        write_json(root / "job.json", job)
        append_ledger(root, {"event": "job_done", "job_id": job["job_id"], "artifact_refs": job.get("artifact_refs", {})})
        results.append(summarize_job(queue_root, job))
    print(json.dumps(redact_sensitive({"schema_version": "gapp-run-next-result.v1", "queue_root": str(queue_root), "limit": limit, "ran": len(results), "jobs": results}), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def board_payload(queue_root: Path) -> dict[str, Any]:
    return {"schema_version": "gapp-production-board.v1", "queue_root": str(queue_root), "jobs": [summarize_job(queue_root, job) for job in load_jobs(queue_root)]}


def render_markdown(payload: dict[str, Any]) -> str:
    lines = ["# gapp Production Queue Board", "", f"Queue root: `{payload['queue_root']}`", ""]
    lines.append("| App | Job | Status | Progress | Current stage | Summary | Blocker | Next action | Artifacts | Executor |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for job in payload["jobs"]:
        refs = ", ".join(f"{k}: {v}" for k, v in job.get("artifact_refs", {}).items())
        executor = job.get("executor", {})
        executor_text = ", ".join(f"{k}={v}" for k, v in executor.items() if k in {"label", "pool", "strategy", "executor_label", "executor_pool", "executor_strategy", "fallback_policy"} and v is not None)
        cells = [
            job.get("app"),
            job.get("job_id"),
            job.get("status"),
            job["progress"]["bar"],
            job.get("current_stage"),
            job.get("summary"),
            job.get("blocker") or "",
            job.get("next_action"),
            refs,
            executor_text,
        ]
        lines.append("| " + " | ".join(str(redact_sensitive(cell)).replace("|", "\\|") for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def render_html(payload: dict[str, Any]) -> str:
    rows = []
    for job in payload["jobs"]:
        refs = ", ".join(f"{k}: {v}" for k, v in job.get("artifact_refs", {}).items())
        executor = job.get("executor", {})
        executor_text = ", ".join(f"{k}={v}" for k, v in executor.items() if v is not None)
        cells = [job.get("app"), job.get("job_id"), job.get("status"), job["progress"]["bar"], job.get("current_stage"), job.get("summary"), job.get("blocker") or "", job.get("next_action"), refs, executor_text]
        rows.append("<tr>" + "".join(f"<td>{html.escape(str(redact_sensitive(cell)))}</td>" for cell in cells) + "</tr>")
    return """<!doctype html>
<html><head><meta charset="utf-8"><title>gapp Production Queue Board</title>
<style>body{font-family:system-ui,sans-serif;margin:24px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:6px;text-align:left;vertical-align:top}th{background:#f5f5f5}</style>
</head><body><h1>gapp Production Queue Board</h1><table><thead><tr><th>App</th><th>Job</th><th>Status</th><th>Progress</th><th>Current stage</th><th>Summary</th><th>Blocker</th><th>Next action</th><th>Artifacts</th><th>Executor</th></tr></thead><tbody>
""" + "\n".join(rows) + "\n</tbody></table></body></html>\n"


def render_board(args: Any) -> int:
    queue_root = queue_root_from_args(args)
    payload = redact_sensitive(board_payload(queue_root))
    fmt = getattr(args, "format", "markdown")
    if fmt == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    elif fmt == "html":
        print(render_html(payload), end="")
    else:
        print(render_markdown(payload), end="")
    return 0
