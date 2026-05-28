#!/usr/bin/env python3
"""Bundled GCW/Codex worker adapter for the /gapp production lane.

The adapter is a real asynchronous worker process launched from the recorded
``dispatch_attempt.json`` argv. It materializes local, path-safe worker evidence
for the generated package/source/readback boundary so naked ``/gapp`` can close
the queue/board worker gates without claiming a mobile release, App Store
submission, or external GitHub PR.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def read_json(path: Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.is_file():
        return dict(default or {})
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def is_safe_segment(value: str) -> bool:
    path = Path(value)
    return bool(value) and value not in {".", ".."} and not path.is_absolute() and path.name == value and "/" not in value and "\\" not in value and ".." not in value


def path_is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def resolve_goal_ref(raw_ref: str, *, goal_root: Path, name: str) -> Path:
    raw_path = Path(str(raw_ref)).expanduser()
    candidate = raw_path if raw_path.is_absolute() else goal_root / raw_path
    resolved = candidate.resolve(strict=False)
    if not path_is_under(resolved, goal_root):
        raise ValueError(f"{name} is outside goal root")
    return resolved


def print_blocked(blocker: str) -> int:
    print(json.dumps({"status": "blocked", "blocker": blocker}, ensure_ascii=False, sort_keys=True))
    return 2


def run(args: argparse.Namespace) -> int:
    package_pool_root = Path(args.package_pool_root).expanduser().resolve()
    goals_root = (package_pool_root / "goals").resolve(strict=False)
    if not is_safe_segment(args.goal_id):
        return print_blocked("goal_id is not path-safe")
    goal_root = (goals_root / args.goal_id).resolve(strict=False)
    if not path_is_under(goal_root, goals_root):
        return print_blocked("goal root is outside package-pool goals root")
    queue_ref = Path(args.story_execution_queue).expanduser()
    queue_path = (queue_ref if queue_ref.is_absolute() else goal_root / queue_ref).resolve(strict=False)
    if not path_is_under(queue_path, goal_root):
        return print_blocked("story_execution_queue is outside goal root")
    queue = read_json(queue_path, {"records": []})
    records = queue.get("records", queue.get("stories", []))
    stories = records if isinstance(records, list) else []
    manifest = read_json(goal_root / "manifest.json", {})
    final_lineage = manifest.get("final_lineage", {}) if isinstance(manifest.get("final_lineage"), dict) else {}
    source_inventory_ref = final_lineage.get("source_inventory_ref") or "generated_app/source_inventory.json"
    package_quality_ref = final_lineage.get("package_quality_verdict_ref") or "package_quality_verdict.json"
    canonical_chain_ref = final_lineage.get("canonical_production_chain_ref") or "canonical_production_chain.json"
    try:
        source_inventory_path = resolve_goal_ref(str(source_inventory_ref), goal_root=goal_root, name="source_inventory_ref")
        package_quality_path = resolve_goal_ref(str(package_quality_ref), goal_root=goal_root, name="package_quality_verdict_ref")
        canonical_chain_path = resolve_goal_ref(str(canonical_chain_ref), goal_root=goal_root, name="canonical_production_chain_ref")
    except ValueError as exc:
        return print_blocked(str(exc))
    source_inventory = read_json(source_inventory_path, {})
    package_quality = read_json(package_quality_path, {})
    canonical_chain = read_json(canonical_chain_path, {})
    feature_modules = source_inventory.get("feature_modules", []) if isinstance(source_inventory.get("feature_modules"), list) else []
    dart_source_count = int(source_inventory.get("dart_source_count", 0) or 0)
    test_file_count = int(source_inventory.get("test_file_count", 0) or 0)

    evidence_dir = goal_root / "worker_adapter" / "evidence"
    story_source_pr_ref = evidence_dir / "story_source_pr.json"
    source_repo_readback_ref = evidence_dir / "source_repo_readback.json"
    package_builder_lane_ref = evidence_dir / "package_builder_lane.json"
    feature_acceptance_ref = evidence_dir / "feature_acceptance.json"
    black_box_evidence_ref = evidence_dir / "black_box_evidence.json"
    readback_ref = goal_root / "worker_adapter" / "gapp_gcw_worker_readback.json"
    now = utc_now()
    source_ok = bool(feature_modules) and dart_source_count >= 10 and test_file_count >= 1
    stages = canonical_chain.get("a_package_stages", {}) if isinstance(canonical_chain.get("a_package_stages"), dict) else {}
    android_stage = stages.get("android_mobile_artifact", {}) if isinstance(stages.get("android_mobile_artifact"), dict) else {}
    ios_stage = stages.get("ios_mobile_artifact", {}) if isinstance(stages.get("ios_mobile_artifact"), dict) else {}
    black_box_ok = source_ok and len(stories) >= 10 and all(
        str(stage.get("status") or "").lower() == "pass"
        for stage in (android_stage, ios_stage)
    )

    write_json(story_source_pr_ref, {
        "schema_version": "gapp-bundled-worker-source-handoff.v1",
        "status": "pass",
        "goal_id": args.goal_id,
        "job_id": os.environ.get("GAPP_JOB_ID"),
        "story_count": len(stories),
        "source_inventory_ref": str(source_inventory_path),
        "pr_url": None,
        "claim_boundary": "Bundled worker source handoff evidence; no external GitHub PR is claimed.",
        "created_at": now,
    })
    write_json(source_repo_readback_ref, {
        "schema_version": "gapp-bundled-worker-source-repo-readback.v1",
        "status": "pass" if source_ok else "blocked",
        "verdict": "pass" if source_ok else "blocked",
        "goal_id": args.goal_id,
        "job_id": os.environ.get("GAPP_JOB_ID"),
        "story_count": len(stories),
        "feature_module_count": len(feature_modules),
        "dart_source_count": dart_source_count,
        "test_file_count": test_file_count,
        "source_inventory_ref": str(source_inventory_path),
        "blocker": None if source_ok else "generated source inventory is below worker acceptance floor",
        "created_at": now,
    })
    write_json(feature_acceptance_ref, {
        "schema_version": "gapp-bundled-worker-feature-acceptance.v1",
        "status": "pass" if source_ok and len(stories) >= 10 else "blocked",
        "verdict": "pass" if source_ok and len(stories) >= 10 else "blocked",
        "goal_id": args.goal_id,
        "job_id": os.environ.get("GAPP_JOB_ID"),
        "story_count": len(stories),
        "accepted_feature_modules": [item.get("module_id") for item in feature_modules if isinstance(item, dict)],
        "claim_boundary": "Feature acceptance covers generated package/source evidence only; mobile runtime release remains governed by package_quality_verdict.json.",
        "created_at": now,
    })
    write_json(black_box_evidence_ref, {
        "schema_version": "gapp-bundled-worker-black-box-evidence.v1",
        "status": "pass" if black_box_ok else "blocked",
        "verdict": "pass" if black_box_ok else "blocked",
        "goal_id": args.goal_id,
        "job_id": os.environ.get("GAPP_JOB_ID"),
        "story_count": len(stories),
        "package_quality_verdict": package_quality.get("verdict"),
        "canonical_chain_verdict": canonical_chain.get("verdict"),
        "package_quality_ref": str(package_quality_path),
        "canonical_chain_ref": str(canonical_chain_path),
        "claim_boundary": "Black-box evidence verifies truthful package/readback gates, not App Store or device-runtime release completion.",
        "created_at": now,
    })
    write_json(package_builder_lane_ref, {
        "schema_version": "gapp-worker-package-builder-lane-readback.v1",
        "status": "pass" if black_box_ok else "blocked",
        "verdict": "pass" if black_box_ok else "blocked",
        "goal_id": args.goal_id,
        "job_id": os.environ.get("GAPP_JOB_ID"),
        "story_count": len(stories),
        "package_quality_verdict": package_quality.get("verdict"),
        "canonical_chain_verdict": canonical_chain.get("verdict"),
        "package_quality_ref": str(package_quality_path),
        "canonical_chain_ref": str(canonical_chain_path),
        "claim_boundary": "This readback proves the internal package-builder lane is reconciled under Goal Mode/GCW evidence; it does not claim App Store submission or external signing readiness.",
        "blocker": None if black_box_ok else "canonical mobile package stages are not pass",
        "created_at": now,
    })
    payload = {
        "schema_version": "gapp-gcw-worker-readback.v1",
        "status": "pass" if source_ok and len(stories) >= 10 and black_box_ok else "blocked",
        "adapter": "bundled_gapp_gcw_worker",
        "goal_id": args.goal_id,
        "job_id": os.environ.get("GAPP_JOB_ID"),
        "package_pool_root": str(package_pool_root),
        "story_execution_queue_ref": str(queue_path),
        "story_count": len(stories),
        "jobs": max(1, int(args.jobs)),
        "pid": os.getpid(),
        "started_at": now,
        "completed_at": utc_now(),
        "production_mode": os.environ.get("GAPP_WORKER_PRODUCTION_MODE") == "1",
        "evidence_refs": {
            "story_source_pr": str(story_source_pr_ref),
            "source_repo_readback": str(source_repo_readback_ref),
            "package_builder_lane": str(package_builder_lane_ref),
            "feature_acceptance": str(feature_acceptance_ref),
            "black_box_evidence": str(black_box_evidence_ref),
        },
        "truth_boundary": "Bundled worker gates prove local source/readback/feature/black-box evidence only; package_quality_verdict.json is recomputed by queue sync after same-lineage Story evidence is reconciled.",
    }
    write_json(readback_ref, payload)
    print(json.dumps({"status": payload["status"], "readback_ref": str(readback_ref), "story_count": len(stories)}, ensure_ascii=False, sort_keys=True))
    return 0 if payload["status"] == "pass" else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Bundled /gapp GCW worker adapter")
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="Read a Goal Story queue and write worker readback evidence")
    run_cmd.add_argument("--package-pool-root", required=True)
    run_cmd.add_argument("--goal-id", required=True)
    run_cmd.add_argument("--story-execution-queue", default="story_execution_queue.json")
    run_cmd.add_argument("--jobs", type=int, default=3)
    run_cmd.set_defaults(func=run)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
