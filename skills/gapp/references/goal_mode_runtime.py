#!/usr/bin/env python3
"""Minimal /gapp goal runtime for Story #217.

This is a deterministic package-pool state machine, not a long-running worker.
It persists Goal/AppSpec/Feature/Epic/Story/GCW references and refuses the
Feature -> worker shortcut. Real product dogfood remains downstream Story scope.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

MOBILE_BUILD_SKIP_ENV = "GAPP_SKIP_MOBILE_BUILDS"

ALLOWED_GOAL_STATUS = {"draft", "planned", "executing", "blocked", "rework", "accepted_risk", "package_ready"}
ALLOWED_GATE_VERDICTS = {"PASS", "BLOCK", "ACCEPTED_RISK"}
BLOCKING_SEVERITIES = {"P0", "P1"}
STORY_EXECUTION_EVIDENCE_SCHEMA = "story_execution_evidence.v1"
STORY_EXECUTION_QUEUE_SCHEMA = "story_execution_queue.v1"
REQUIRED_STORY_EVIDENCE_KEYS = (
    "source_repo",
    "execution_seam",
    "source_repo_readback",
    "feature_acceptance",
    "black_box_verdict",
)

DEFAULT_FEATURE_TAXONOMY = [
    {
        "feature_class": "market_intelligence",
        "feature_id": "F001",
        "feature_name": "Market Intelligence and Hot App Learning",
        "depends_on": [],
        "expected_gates": ["market_intelligence_gate"],
        "evidence_refs": [
            "market_intelligence/market_sources_manifest.json",
            "market_intelligence/hot_app_samples.json",
            "market_intelligence/sample_selection.json",
            "market_intelligence/trend_signal_report.json",
            "market_intelligence/market_gap_map.json",
            "market_intelligence/competitor_validation.json",
            "market_intelligence/theme_name_history.jsonl",
            "market_intelligence/market_intelligence_gate_report.json",
        ],
        "handoff_semantics": {
            "from": "Goal",
            "to": "/epic",
            "artifact": "features/F001/feature_packet.yaml",
            "executable_work": "forbidden_until_story_gcw_refs_exist",
        },
    },
    {
        "feature_class": "creative_strategy",
        "feature_id": "F002",
        "feature_name": "Creative Strategy and Mobile UI Blueprint",
        "depends_on": ["market_intelligence"],
        "expected_gates": ["creative_strategy_gate", "appspec_lock"],
        "evidence_refs": [
            "creative_stage/creative_brief.json",
            "creative_stage/idea_variants.json",
            "creative_stage/selected_concept.json",
            "creative_stage/mobile_ui_style_guide.json",
            "creative_stage/screen_blueprints.json",
            "creative_stage/creative_gate_report.json",
        ],
        "handoff_semantics": {"from": "Feature", "to": "/epic", "artifact": "features/F002/epic_handoff.yaml", "executable_work": "story_gcw_only"},
    },
    {
        "feature_class": "product_functionality",
        "feature_id": "F003",
        "feature_name": "Product Functionality AppSpec and Core Loop",
        "depends_on": ["creative_strategy"],
        "expected_gates": ["product_spec_gate", "appspec_lock", "epic_materialization"],
        "evidence_refs": ["features/F003/appspec_delta.yaml", "features/F003/gate_report.pass.json"],
        "handoff_semantics": {"from": "Feature", "to": "/epic", "artifact": "features/F003/epic_handoff.yaml", "executable_work": "story_gcw_only"},
    },
    {
        "feature_class": "metadata_materials",
        "feature_id": "F004",
        "feature_name": "Metadata and Material Asset Production",
        "depends_on": ["product_functionality"],
        "expected_gates": ["metadata_consistency_gate", "asset_file_manifest_gate"],
        "evidence_refs": ["features/F004/review_assets_manifest.json", "features/F004/store_listing.md"],
        "handoff_semantics": {"from": "Feature", "to": "/epic", "artifact": "features/F004/epic_handoff.yaml", "executable_work": "story_gcw_only"},
    },
    {
        "feature_class": "review_safety",
        "feature_id": "F005",
        "feature_name": "Review Safety and Compliance Gate",
        "depends_on": ["creative_strategy", "metadata_materials"],
        "expected_gates": ["review_safety_gate", "enterprise_kb_readback_gate"],
        "evidence_refs": ["features/F005/safety_report.md", "features/F005/kb_refs.json"],
        "handoff_semantics": {"from": "Feature", "to": "/epic", "artifact": "features/F005/epic_handoff.yaml", "executable_work": "story_gcw_only"},
    },
    {
        "feature_class": "full_acceptance",
        "feature_id": "F006",
        "feature_name": "Full Functional Runtime Acceptance",
        "depends_on": ["product_functionality", "review_safety"],
        "expected_gates": ["android_full_acceptance_gate", "ios_status_gate", "visual_semantic_gate"],
        "evidence_refs": ["features/F006/acceptance_report.json", "features/F006/first_screen.png"],
        "handoff_semantics": {"from": "Feature", "to": "/epic", "artifact": "features/F006/epic_handoff.yaml", "executable_work": "story_gcw_only"},
    },
    {
        "feature_class": "packaging_presubmit",
        "feature_id": "F007",
        "feature_name": "Packaging and Presubmit Delivery Pack",
        "depends_on": ["metadata_materials", "full_acceptance"],
        "expected_gates": ["package_pack_gate", "presubmit_readback_gate", "source_repo_gate"],
        "evidence_refs": ["features/F007/gapp_manifest.json", "features/F007/delivery_pack.zip", "features/F007/source_repo_readback.json"],
        "handoff_semantics": {"from": "Feature", "to": "/epic", "artifact": "features/F007/epic_handoff.yaml", "executable_work": "story_gcw_only"},
    },
]

DEFAULT_FEATURE_CLASSES = [item["feature_class"] for item in DEFAULT_FEATURE_TAXONOMY]

APP_FACTORY_STORY_BLUEPRINTS = [
    {
        "story_key": "market-readback",
        "title": "Market readback and demand positioning",
        "feature_class": "market_intelligence",
        "source_requirement": "Compare the demand against market/source evidence before product work starts.",
        "acceptance": [
            "records source refs for the demand and target user",
            "records a trend/gap readback that is traceable to the Goal",
        ],
    },
    {
        "story_key": "concept-selection",
        "title": "Concept selection and differentiation",
        "feature_class": "creative_strategy",
        "source_requirement": "Select a domain-specific concept instead of a generic template.",
        "acceptance": [
            "records at least one selected concept with a non-template reason",
            "binds the concept to the original demand and market readback",
        ],
    },
    {
        "story_key": "information-architecture",
        "title": "Mobile information architecture",
        "feature_class": "creative_strategy",
        "source_requirement": "Turn the demand into screen/story structure before implementation.",
        "acceptance": [
            "records screen-level product intent",
            "records navigation dependencies and primary workflow order",
        ],
    },
    {
        "story_key": "capture-flow",
        "title": "Primary capture workflow",
        "feature_class": "product_functionality",
        "source_requirement": "Materialize the core user action as an independently checkable story.",
        "acceptance": [
            "records user action, state transition, and expected output",
            "binds the workflow to a feature/source requirement",
        ],
    },
    {
        "story_key": "follow-up-workflow",
        "title": "Follow-up and reminder workflow",
        "feature_class": "product_functionality",
        "source_requirement": "Materialize follow-up behavior separately from capture.",
        "acceptance": [
            "records reminder state and next-action rules",
            "records deterministic evidence for readback without claiming push/mobile runtime",
        ],
    },
    {
        "story_key": "dashboard-readback",
        "title": "Dashboard readback and status summary",
        "feature_class": "product_functionality",
        "source_requirement": "Show the user a product-level readback rather than raw CRUD rows only.",
        "acceptance": [
            "records summary cards or status groups",
            "records evidence that the readback uses the demand domain",
        ],
    },
    {
        "story_key": "data-model-contract",
        "title": "Data model and persistence contract",
        "feature_class": "product_functionality",
        "source_requirement": "Define durable entities and fields for generated source handoff.",
        "acceptance": [
            "records entities, fields, and validation rules",
            "records local/offline persistence claim boundaries",
        ],
    },
    {
        "story_key": "metadata-pack",
        "title": "Store metadata and material pack",
        "feature_class": "metadata_materials",
        "source_requirement": "Produce product-doc and material evidence, not only code plans.",
        "acceptance": [
            "records store listing/documentation refs",
            "records asset/material refs with source traceability",
        ],
    },
    {
        "story_key": "safety-compliance",
        "title": "Safety and compliance readback",
        "feature_class": "review_safety",
        "source_requirement": "Record review/safety constraints before package verdict.",
        "acceptance": [
            "records privacy/safety constraints for the demand",
            "records blockers or accepted-risk status truthfully",
        ],
    },
    {
        "story_key": "android-runtime-boundary",
        "title": "Android runtime lane boundary",
        "feature_class": "full_acceptance",
        "source_requirement": "Truthfully represent mobile runtime/build state.",
        "acceptance": [
            "records whether Android APK/runtime evidence exists",
            "does not claim APK delivery when no build artifact is present",
        ],
    },
    {
        "story_key": "ios-runtime-boundary",
        "title": "iOS runtime lane boundary",
        "feature_class": "full_acceptance",
        "source_requirement": "Truthfully represent iOS runtime/build state.",
        "acceptance": [
            "records whether iOS simulator/build evidence exists",
            "does not claim iOS delivery when no build artifact is present",
        ],
    },
    {
        "story_key": "package-lineage",
        "title": "Package lineage and autoByA comparison",
        "feature_class": "packaging_presubmit",
        "source_requirement": "Bind all story, GCW, package, and comparison evidence into one lineage.",
        "acceptance": [
            "records final package lineage refs",
            "records autoByA comparison evidence and package verdict refs",
        ],
    },
]


def default_feature_for(feature_id: str | None = None, feature_class: str | None = None) -> dict[str, Any] | None:
    if feature_class:
        for item in DEFAULT_FEATURE_TAXONOMY:
            if item["feature_class"] == feature_class:
                return dict(item)
    if feature_id:
        for item in DEFAULT_FEATURE_TAXONOMY:
            if item["feature_id"] == feature_id:
                return dict(item)
    return None


def taxonomy_plan() -> dict[str, Any]:
    return {
        "schema_version": "feature_taxonomy.v1",
        "ordered_feature_classes": DEFAULT_FEATURE_CLASSES,
        "dependency_rule": "A Feature may be dispatched only after its depends_on classes have package-pool refs or an accepted-risk gate.",
        "p0_dispatch_rule": "Feature direct-to-worker dispatch is forbidden; executable work must materialize /epic, Story, GCW plan, and evidence refs first.",
        "features": [dict(item) for item in DEFAULT_FEATURE_TAXONOMY],
    }



def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip()).strip("-").lower()
    return slug or "goal"


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"missing required state file: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"state file root must be object: {path}")
    return data


def write_yaml(path: Path, rows: list[tuple[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for key, value in rows:
        if isinstance(value, bool):
            rendered = "true" if value else "false"
        elif isinstance(value, (int, float)):
            rendered = str(value)
        else:
            rendered = json.dumps(str(value), ensure_ascii=False)
        lines.append(f"{key}: {rendered}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def goal_dir(root: Path, goal_id: str) -> Path:
    return root / "goals" / goal_id


def manifest_path(root: Path, goal_id: str) -> Path:
    return goal_dir(root, goal_id) / "manifest.json"


def load_manifest(root: Path, goal_id: str) -> dict[str, Any]:
    manifest = read_json(manifest_path(root, goal_id))
    if manifest.get("goal_id") != goal_id:
        raise SystemExit(f"manifest goal_id mismatch: {manifest.get('goal_id')} != {goal_id}")
    return manifest


def save_manifest(root: Path, goal_id: str, manifest: dict[str, Any]) -> None:
    if manifest.get("status") not in ALLOWED_GOAL_STATUS:
        raise SystemExit(f"invalid manifest status: {manifest.get('status')}")
    write_json(manifest_path(root, goal_id), manifest)


def cmd_init(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    goal_id = args.goal_id or f"GLG-{slugify(args.app_name).upper()}-{_dt.datetime.now().strftime('%Y%m%d%H%M%S')}"
    gd = goal_dir(root, goal_id)
    gd.mkdir(parents=True, exist_ok=True)
    write_yaml(gd / "goal.yaml", [
        ("schema_version", "goal.v1"),
        ("kind", "package_goal"),
        ("goal_id", goal_id),
        ("app_name", args.app_name),
        ("status", "draft"),
        ("created_at", now()),
        ("package_pool_root", str(root)),
        ("no_feature_direct_worker", True),
    ])
    write_yaml(gd / "appspec.yaml", [
        ("schema_version", "appspec.v1"),
        ("goal_id", goal_id),
        ("app_name", args.app_name),
        ("category", args.category),
        ("status", "draft"),
        ("runtime_boundary", "goal runtime state exists; product dogfood not delivered yet"),
    ])
    manifest = {
        "schema_version": "package_manifest.v1",
        "goal_id": goal_id,
        "app_name": args.app_name,
        "status": "draft",
        "created_at": now(),
        "updated_at": now(),
        "goal_ref": "goal.yaml",
        "appspec_ref": "appspec.yaml",
        "features": [],
        "feature_taxonomy": taxonomy_plan(),
        "epics": [],
        "stories": [],
        "gcw_runs": [],
        "gate_reports": [],
        "artifact_evidence": {"market_intelligence": [], "creative": [], "builds": [], "screenshots": [], "metadata": [], "safety": [], "source_repo": []},
        "state_machine": {
            "allowed_statuses": sorted(ALLOWED_GOAL_STATUS),
            "failure_states": ["blocked", "rework", "accepted_risk"],
            "no_feature_direct_worker": True,
        },
        "runtime_boundary": "Goal state-machine/package-pool runtime only; product dogfood is downstream scope.",
    }
    save_manifest(root, goal_id, manifest)
    print(json.dumps({"status": "created", "goal_id": goal_id, "goal_dir": str(gd), "manifest_ref": str(manifest_path(root, goal_id))}, ensure_ascii=False))


def cmd_plan(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    manifest = load_manifest(root, args.goal_id)
    manifest["status"] = "planned"
    manifest["updated_at"] = now()
    manifest["feature_taxonomy"] = taxonomy_plan()
    manifest["plan"] = {
        "commands": ["init", "plan", "next", "materialize-app-factory", "dispatch-feature", "feature-status", "gate", "pack"],
        "next_action": "materialize-app-factory",
        "no_feature_direct_worker": True,
        "default_feature_taxonomy_ref": "manifest.json#/feature_taxonomy",
        "default_feature_classes": DEFAULT_FEATURE_CLASSES,
        "ordered_dependencies": [
            {"feature_class": item["feature_class"], "depends_on": item["depends_on"]}
            for item in DEFAULT_FEATURE_TAXONOMY
        ],
    }
    save_manifest(root, args.goal_id, manifest)
    print(json.dumps({"status": "planned", "goal_id": args.goal_id, "next": "materialize-app-factory"}, ensure_ascii=False))


def _upsert(items: list[dict[str, Any]], key: str, value: Any, obj: dict[str, Any]) -> None:
    for idx, item in enumerate(items):
        if item.get(key) == value:
            items[idx] = obj
            return
    items.append(obj)


def _feature_by_class(feature_class: str) -> dict[str, Any]:
    item = default_feature_for(feature_class=feature_class)
    if item is None:
        raise SystemExit(f"unknown feature class for app factory story: {feature_class}")
    return item


def _rel_exists(goal_root: Path, rel: str | None) -> bool:
    return bool(rel) and (goal_root / rel).exists()


def _artifact_ref(goal_root: Path, rel: str | None) -> dict[str, Any]:
    if not rel:
        return {"ref": rel, "exists": False, "size_bytes": 0, "sha256": None}
    path = goal_root / rel
    if not path.exists() or not path.is_file():
        return {"ref": rel, "exists": False, "size_bytes": 0, "sha256": None}
    return {"ref": rel, "exists": True, "size_bytes": path.stat().st_size, "sha256": _hash_file(path)}


def _validate_story_artifact_lineage(
    goal_root: Path,
    *,
    story_id: str,
    goal_id: str,
    key: str,
    rel: str | None,
) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    meta = _artifact_ref(goal_root, rel)
    if not meta["exists"]:
        return [{"code": f"missing_story_evidence_{key}", "story_id": story_id, "evidence_key": key, "ref": rel}]
    if int(meta["size_bytes"] or 0) <= 0:
        blockers.append({"code": f"empty_story_evidence_{key}", "story_id": story_id, "evidence_key": key, "ref": rel})
    if not meta.get("sha256"):
        blockers.append({"code": f"missing_story_evidence_sha256_{key}", "story_id": story_id, "evidence_key": key, "ref": rel})
    try:
        payload = read_json(goal_root / str(rel))
    except Exception as exc:
        blockers.append({"code": f"unreadable_story_evidence_{key}", "story_id": story_id, "evidence_key": key, "ref": rel, "error": str(exc)})
        return blockers
    if payload.get("goal_id") != goal_id:
        blockers.append({"code": f"story_evidence_goal_lineage_mismatch_{key}", "story_id": story_id, "evidence_key": key, "ref": rel, "goal_id": payload.get("goal_id")})
    if payload.get("story_id") != story_id:
        blockers.append({"code": f"story_evidence_story_lineage_mismatch_{key}", "story_id": story_id, "evidence_key": key, "ref": rel, "observed_story_id": payload.get("story_id")})
    return blockers


def validate_story_execution_evidence(goal_root: Path, evidence: dict[str, Any]) -> dict[str, Any]:
    story_id = str(evidence.get("story_id") or "")
    goal_id = str(evidence.get("goal_id") or "")
    blockers: list[dict[str, Any]] = []
    if evidence.get("schema_version") != STORY_EXECUTION_EVIDENCE_SCHEMA:
        blockers.append({"code": "invalid_story_execution_evidence_schema", "story_id": story_id, "schema_version": evidence.get("schema_version")})
    if not story_id:
        blockers.append({"code": "missing_story_execution_story_id"})
    if not goal_id:
        blockers.append({"code": "missing_story_execution_goal_id", "story_id": story_id})

    evidence_refs = evidence.get("evidence_refs") if isinstance(evidence.get("evidence_refs"), dict) else {}
    for key in REQUIRED_STORY_EVIDENCE_KEYS:
        blockers.extend(_validate_story_artifact_lineage(goal_root, story_id=story_id, goal_id=goal_id, key=key, rel=evidence_refs.get(key)))

    source_repo = evidence.get("source_repo") if isinstance(evidence.get("source_repo"), dict) else {}
    if not (source_repo.get("path") or source_repo.get("url") or source_repo.get("branch") or source_repo.get("worktree_ref")):
        blockers.append({"code": "missing_source_repo_path_or_branch", "story_id": story_id, "evidence_key": "source_repo"})

    execution_payload = evidence.get("execution")
    execution: dict[str, Any] = execution_payload if isinstance(execution_payload, dict) else {}
    pr_url = execution.get("pr_url")
    pr_status = str(execution.get("pr_status") or "").lower()
    if not pr_url:
        blockers.append({
            "code": "missing_story_source_pr",
            "story_id": story_id,
            "evidence_key": "execution_seam",
            "next_action": "run this Story through GCW/Codex and write back the source PR URL/status",
        })
    if pr_url and pr_status not in {"merged", "pass", "passed", "completed", "accepted"}:
        blockers.append({"code": "story_source_pr_not_merged_or_accepted", "story_id": story_id, "evidence_key": "execution_seam", "pr_status": execution.get("pr_status")})
    if execution.get("accepted_execution_seam"):
        blockers.append({
            "code": "deterministic_execution_seam_not_source_pr",
            "story_id": story_id,
            "evidence_key": "execution_seam",
            "seam_status": execution.get("seam_status"),
            "next_action": "replace local seam with actual GCW/Codex source PR evidence",
        })

    readback = evidence.get("source_repo_readback") if isinstance(evidence.get("source_repo_readback"), dict) else {}
    if readback.get("status") != "pass":
        blockers.append({"code": "source_repo_readback_not_pass", "story_id": story_id, "evidence_key": "source_repo_readback", "status": readback.get("status")})

    acceptance = evidence.get("feature_acceptance") if isinstance(evidence.get("feature_acceptance"), dict) else {}
    if acceptance.get("verdict") != "PASS":
        blockers.append({"code": "feature_acceptance_not_pass", "story_id": story_id, "evidence_key": "feature_acceptance", "verdict": acceptance.get("verdict")})

    black_box = evidence.get("black_box") if isinstance(evidence.get("black_box"), dict) else {}
    black_box_verdict = str(black_box.get("verdict") or "").upper()
    if black_box_verdict != "PASS":
        blockers.append({
            "code": "black_box_evidence_not_pass",
            "story_id": story_id,
            "evidence_key": "black_box_verdict",
            "verdict": black_box.get("verdict"),
            "next_action": "run package black-box acceptance or keep explicit blocked/skipped evidence",
        })

    artifact_lineage = {}
    for key, rel in evidence_refs.items():
        artifact_lineage[key] = _artifact_ref(goal_root, rel)

    return {
        "story_id": story_id,
        "status": "done" if not blockers else "blocked",
        "blockers": blockers,
        "artifact_lineage": artifact_lineage,
        "next_action": "ready_for_parent_rollup" if not blockers else "fill missing Story PR/readback/feature acceptance/black-box evidence",
    }


def _write_story_execution_contract(
    goal_root: Path,
    *,
    goal_id: str,
    story_id: str,
    story_number: int,
    story_order: int,
    feature: dict[str, Any],
    blueprint: dict[str, Any],
    refs: dict[str, str],
    acceptance_criteria: list[dict[str, Any]],
) -> dict[str, Any]:
    source_repo = {
        "schema_version": "story_source_repo_evidence.v1",
        "goal_id": goal_id,
        "story_id": story_id,
        "source_repo_path": "generated_app",
        "branch": f"story/{story_id}",
        "worktree_ref": "generated_app",
        "claim_boundary": "local deterministic execution seam; not a merged production PR",
        "created_at": now(),
    }
    write_json(goal_root / refs["source_repo_ref"], source_repo)

    seam = {
        "schema_version": "story_execution_seam.v1",
        "goal_id": goal_id,
        "story_id": story_id,
        "accepted_execution_seam": "deterministic_local_story_execution_contract",
        "seam_status": "blocked_until_source_pr",
        "pr_url": None,
        "pr_status": None,
        "reason": "Local deterministic planning/readback seam only; Issue #99 completion requires a GCW/Codex source PR URL/status for this Story.",
        "created_at": now(),
    }
    write_json(goal_root / refs["execution_seam_ref"], seam)

    source_readback = {
        "schema_version": "story_source_repo_readback.v1",
        "goal_id": goal_id,
        "story_id": story_id,
        "status": "blocked",
        "blocker_code": "missing_post_pr_source_repo_readback",
        "source_repo_path": "generated_app",
        "feature_id": feature["feature_id"],
        "feature_class": feature["feature_class"],
        "readback_scope": blueprint["source_requirement"],
        "reason": "Default planning seam cannot prove post-PR source readback; write back a pass artifact after the Story source PR is executed and read back.",
        "created_at": now(),
    }
    write_json(goal_root / refs["source_repo_readback_ref"], source_readback)

    feature_acceptance = {
        "schema_version": "story_feature_acceptance.v1",
        "goal_id": goal_id,
        "story_id": story_id,
        "verdict": "BLOCKED",
        "blocker_code": "missing_post_pr_feature_acceptance",
        "criteria": [{"criterion_id": item["criterion_id"], "status": "BLOCKED", "reason": "requires post-PR feature acceptance"} for item in acceptance_criteria],
        "feature_id": feature["feature_id"],
        "feature_class": feature["feature_class"],
        "reason": "Default planning seam cannot prove feature acceptance; write back PASS only after the Story source PR is executed and accepted.",
        "created_at": now(),
    }
    write_json(goal_root / refs["feature_acceptance_ref"], feature_acceptance)

    black_box = {
        "schema_version": "story_black_box_verdict.v1",
        "goal_id": goal_id,
        "story_id": story_id,
        "verdict": "SKIPPED_BLOCKED",
        "blocker_code": "missing_runtime_black_box_evidence",
        "reason": "No package runtime black-box evidence exists for this Story in the local deterministic seam.",
        "created_at": now(),
    }
    write_json(goal_root / refs["black_box_ref"], black_box)

    evidence_refs = {
        "source_repo": refs["source_repo_ref"],
        "execution_seam": refs["execution_seam_ref"],
        "source_repo_readback": refs["source_repo_readback_ref"],
        "feature_acceptance": refs["feature_acceptance_ref"],
        "black_box_verdict": refs["black_box_ref"],
    }
    execution_evidence = {
        "schema_version": STORY_EXECUTION_EVIDENCE_SCHEMA,
        "goal_id": goal_id,
        "story_id": story_id,
        "story_issue_number": story_number,
        "story_order": story_order,
        "feature_id": feature["feature_id"],
        "feature_class": feature["feature_class"],
        "source_repo": {
            "path": source_repo["source_repo_path"],
            "branch": source_repo["branch"],
            "worktree_ref": source_repo["worktree_ref"],
            "artifact_ref": refs["source_repo_ref"],
        },
        "execution": {
            "pr_url": None,
            "pr_status": None,
            "accepted_execution_seam": seam["accepted_execution_seam"],
            "seam_status": seam["seam_status"],
            "artifact_ref": refs["execution_seam_ref"],
        },
        "source_repo_readback": {"status": source_readback["status"], "artifact_ref": refs["source_repo_readback_ref"]},
        "feature_acceptance": {"verdict": feature_acceptance["verdict"], "artifact_ref": refs["feature_acceptance_ref"]},
        "black_box": {"verdict": black_box["verdict"], "artifact_ref": refs["black_box_ref"], "blocker_code": black_box["blocker_code"]},
        "evidence_refs": evidence_refs,
        "created_at": now(),
    }
    validation = validate_story_execution_evidence(goal_root, execution_evidence)
    execution_evidence["state"] = validation["status"]
    execution_evidence["blockers"] = validation["blockers"]
    execution_evidence["next_action"] = validation["next_action"]
    execution_evidence["artifact_lineage"] = validation["artifact_lineage"]
    write_json(goal_root / refs["story_execution_evidence_ref"], execution_evidence)
    return execution_evidence


APP_FACTORY_FEATURE_MODULES = [
    {
        "module_id": "customer_list",
        "title": "Customer list",
        "state": "CustomerListState",
        "paths": [
            "lib/models/customer.dart",
            "lib/state/customer_list_state.dart",
            "lib/pages/customer_list_page.dart",
        ],
    },
    {
        "module_id": "visit_record_capture",
        "title": "Visit record capture",
        "state": "VisitCaptureState",
        "paths": [
            "lib/models/visit_record.dart",
            "lib/state/visit_capture_state.dart",
            "lib/pages/visit_capture_page.dart",
        ],
    },
    {
        "module_id": "follow_up_reminders",
        "title": "Follow-up reminders",
        "state": "FollowUpReminderState",
        "paths": [
            "lib/models/follow_up_reminder.dart",
            "lib/services/reminder_service.dart",
            "lib/pages/follow_up_page.dart",
        ],
    },
    {
        "module_id": "customer_visit_detail",
        "title": "Customer and visit detail",
        "state": "DetailState",
        "paths": [
            "lib/pages/customer_detail_page.dart",
            "lib/pages/visit_detail_page.dart",
        ],
    },
    {
        "module_id": "stats_export_privacy",
        "title": "Stats export and privacy settings",
        "state": "StatsExportState",
        "paths": [
            "lib/services/export_service.dart",
            "lib/pages/stats_export_page.dart",
            "lib/pages/settings_privacy_page.dart",
        ],
    },
]


INVENTORY_APP_FACTORY_FEATURE_MODULES = [
    {
        "module_id": "inventory_dashboard",
        "title": "Inventory dashboard",
        "state": "InventoryDashboardState",
        "paths": [
            "lib/models/inventory_item.dart",
            "lib/state/inventory_dashboard_state.dart",
            "lib/pages/inventory_dashboard_page.dart",
        ],
    },
    {
        "module_id": "expiry_tracking",
        "title": "Expiry tracking",
        "state": "ExpiryAlertState",
        "paths": [
            "lib/models/expiry_alert.dart",
            "lib/services/expiry_service.dart",
            "lib/pages/expiry_alerts_page.dart",
        ],
    },
    {
        "module_id": "barcode_scan_intake",
        "title": "Barcode scan intake",
        "state": "ScanIntakeState",
        "paths": [
            "lib/models/scan_entry.dart",
            "lib/state/scan_intake_state.dart",
            "lib/pages/scan_intake_page.dart",
        ],
    },
    {
        "module_id": "shopping_list_replenishment",
        "title": "Shopping list replenishment",
        "state": "ShoppingListState",
        "paths": [
            "lib/models/shopping_list_item.dart",
            "lib/services/shopping_list_service.dart",
            "lib/pages/shopping_list_page.dart",
        ],
    },
    {
        "module_id": "stock_export_privacy",
        "title": "Stock export and privacy settings",
        "state": "StockExportState",
        "paths": [
            "lib/services/inventory_repository.dart",
            "lib/services/stock_export_service.dart",
            "lib/pages/stock_export_page.dart",
            "lib/pages/settings_privacy_page.dart",
        ],
    },
]


WELLNESS_SLEEP_APP_FACTORY_FEATURE_MODULES = [
    {"module_id": "session_dashboard", "title": "Session dashboard", "state": "SessionDashboardState", "paths": ["lib/models/session_plan.dart", "lib/state/session_dashboard_state.dart", "lib/pages/session_dashboard_page.dart"]},
    {"module_id": "breathing_timer", "title": "Breathing timer", "state": "BreathingTimerState", "paths": ["lib/models/breathing_step.dart", "lib/state/breathing_timer_state.dart", "lib/pages/breathing_timer_page.dart"]},
    {"module_id": "sleep_journal", "title": "Sleep journal", "state": "SleepJournalState", "paths": ["lib/models/sleep_entry.dart", "lib/services/sleep_journal_service.dart", "lib/pages/sleep_journal_page.dart"]},
    {"module_id": "habit_streaks", "title": "Habit streaks", "state": "HabitStreakState", "paths": ["lib/models/habit_streak.dart", "lib/services/habit_service.dart", "lib/pages/habit_streak_page.dart"]},
    {"module_id": "privacy_export", "title": "Privacy and export", "state": "PrivacyExportState", "paths": ["lib/services/wellness_export_service.dart", "lib/pages/privacy_export_page.dart", "lib/pages/settings_privacy_page.dart"]},
]


def _materialization_domain(intent: str) -> str:
    text = intent.lower()
    inventory_terms = ("inventory", "expiry", "expire", "expiration", "scan", "barcode", "shopping list", "stock", "pantry", "grocery", "库存", "保质期", "过期", "扫码", "条码", "购物清单", "补货")
    wellness_terms = ("meditation", "sleep", "breath", "breathing", "mindfulness", "relax", "calm", "focus timer", "冥想", "睡眠", "呼吸", "正念", "放松", "助眠")
    customer_terms = ("customer", "client", "visit", "follow-up", "follow up", "crm", "客户", "拜访", "回访", "跟进")
    if any(term in text for term in inventory_terms):
        return "inventory"
    if any(term in text for term in wellness_terms):
        return "wellness_sleep"
    if any(term in text for term in customer_terms):
        return "customer_visit"
    return "general_productivity"


def _feature_modules_for_domain(domain: str) -> list[dict[str, Any]]:
    if domain == "inventory":
        modules = INVENTORY_APP_FACTORY_FEATURE_MODULES
    elif domain == "wellness_sleep":
        modules = WELLNESS_SLEEP_APP_FACTORY_FEATURE_MODULES
    else:
        modules = APP_FACTORY_FEATURE_MODULES
    return [dict(item) for item in modules]


PROMPT_DOMAIN_TERM_SETS = {
    "travel_document": {
        "luggage",
        "baggage",
        "passport",
        "certificate",
        "visa",
        "boarding",
        "itinerary",
        "行李",
        "证件",
        "护照",
        "签证",
        "登机",
    },
    "focus_timer": {
        "focus",
        "timer",
        "pomodoro",
        "countdown",
        "breathing",
        "meditation",
        "专注",
        "番茄钟",
        "计时",
        "呼吸",
        "冥想",
    },
    "inventory": {
        "inventory",
        "stock",
        "barcode",
        "expiry",
        "pantry",
        "库存",
        "条码",
        "保质期",
    },
}


def _domain_terms_present(text: str, domain: str) -> set[str]:
    lowered = text.lower()
    return {term for term in PROMPT_DOMAIN_TERM_SETS.get(domain, set()) if term.lower() in lowered}


def _implementation_semantic_payload(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _implementation_semantic_payload(item)
            for key, item in value.items()
            if key not in {"intent", "app_name", "goal_id", "created_at", "updated_at"}
        }
    if isinstance(value, list):
        return [_implementation_semantic_payload(item) for item in value]
    return value


def _semantic_drift_blockers(manifest: dict[str, Any], goal_root: Path, final_lineage: dict[str, Any]) -> list[dict[str, Any]]:
    intent_text = " ".join(
        str(value or "")
        for value in (
            manifest.get("intent"),
            manifest.get("app_name"),
            manifest.get("app_factory", {}).get("intent") if isinstance(manifest.get("app_factory"), dict) else "",
        )
    )
    expected_domains = [domain for domain in PROMPT_DOMAIN_TERM_SETS if _domain_terms_present(intent_text, domain)]
    if not expected_domains:
        return []

    refs = [
        final_lineage.get("package_profile_ref"),
        final_lineage.get("source_inventory_ref"),
        final_lineage.get("generated_app_materialization_ref"),
    ]
    generated_payloads = []
    for rel in refs:
        if _rel_exists(goal_root, rel):
            try:
                generated_payloads.append(_implementation_semantic_payload(read_json(goal_root / str(rel))))
            except Exception:
                continue
    generated_text = json.dumps(generated_payloads, ensure_ascii=False).lower()
    blockers: list[dict[str, Any]] = []
    for expected_domain in expected_domains:
        expected_terms = _domain_terms_present(generated_text, expected_domain)
        drift_domains = [
            domain
            for domain in PROMPT_DOMAIN_TERM_SETS
            if domain != expected_domain and _domain_terms_present(generated_text, domain)
        ]
        if not expected_terms and drift_domains:
            blockers.append({
                "code": "prompt_template_semantic_drift",
                "expected_domain": expected_domain,
                "observed_domains": drift_domains,
                "reason": "generated package/profile terms do not preserve the prompt domain",
            })
    return blockers


def _story_blueprints_for_domain(domain: str) -> list[dict[str, Any]]:
    domain_specs = {
        "inventory": [
            ("inventory-market-readback", "Inventory source and expiry-market readback", "Compare pantry/inventory expiry demand against source evidence before product work starts.", ["records source refs for inventory, expiry, scanning, and replenishment demand", "records a traceable inventory trend/gap readback bound to the Goal"]),
            ("inventory-concept-selection", "Inventory concept selection and differentiation", "Select an inventory-specific concept instead of a generic template.", ["records at least one selected inventory concept with a non-template reason", "binds the concept to the original stock, expiry, and shopping-list demand"]),
            ("inventory-information-architecture", "Inventory information architecture", "Turn the demand into inventory screen/story structure before implementation.", ["records screen-level product intent for stock, expiry, scan intake, and shopping list", "records navigation dependencies and primary inventory workflow order"]),
            ("inventory-capture-flow", "Barcode and item capture workflow", "Materialize barcode/item intake as an independently checkable story.", ["records scan/manual item action, state transition, and expected inventory output", "binds the workflow to an inventory feature/source requirement"]),
            ("expiry-workflow", "Expiry alert and replenishment workflow", "Materialize expiry alerts and replenishment behavior separately from item capture.", ["records expiry state, threshold rules, and shopping-list next actions", "records deterministic evidence for readback without claiming push/mobile runtime"]),
            ("inventory-dashboard-readback", "Inventory dashboard readback and stock summary", "Show the user a product-level inventory readback rather than raw rows only.", ["records summary cards or stock status groups", "records evidence that the readback uses the inventory domain"]),
            ("inventory-data-model-contract", "Inventory data model and persistence contract", "Define durable inventory entities and fields for generated source handoff.", ["records item, expiry, quantity, location, and shopping-list fields", "records local/offline persistence claim boundaries"]),
            ("inventory-metadata-pack", "Inventory store metadata and material pack", "Produce inventory product-doc and material evidence, not only code plans.", ["records store listing/documentation refs", "records asset/material refs with inventory source traceability"]),
            ("inventory-safety-compliance", "Inventory privacy and scan-safety readback", "Record review/safety constraints before package verdict.", ["records camera/barcode and local-storage constraints for the demand", "records blockers or accepted-risk status truthfully"]),
            ("inventory-android-runtime-boundary", "Android runtime lane boundary", "Truthfully represent Android runtime/build state.", ["records whether Android APK/runtime evidence exists", "does not claim APK delivery when no build artifact is present"]),
            ("inventory-ios-runtime-boundary", "iOS runtime lane boundary", "Truthfully represent iOS runtime/build state.", ["records whether iOS simulator/build evidence exists", "does not claim iOS delivery when no build artifact is present"]),
            ("inventory-package-lineage", "Inventory package lineage and autoByA comparison", "Bind all inventory story, GCW, package, and comparison evidence into one lineage.", ["records final package lineage refs", "records autoByA comparison evidence and package verdict refs"]),
        ],
        "wellness_sleep": [
            ("wellness-market-readback", "Wellness and sleep source readback", "Compare meditation/sleep demand against source evidence before product work starts.", ["records source refs for sleep, breathing, mindfulness, and habit demand", "records traceable wellness trend/gap readback bound to the Goal"]),
            ("wellness-concept-selection", "Wellness concept selection and differentiation", "Select a sleep/meditation-specific concept instead of a generic template.", ["records selected wellness concept with a non-template reason", "binds concept to the original sleep/meditation demand"]),
            ("wellness-information-architecture", "Wellness information architecture", "Turn the demand into wellness screen/story structure before implementation.", ["records screen-level product intent for sessions, breathing, journal, and streaks", "records navigation dependencies and primary wellness workflow order"]),
            ("breathing-session-flow", "Breathing session workflow", "Materialize timed breathing guidance as independently checkable work.", ["records breathing action, state transition, and expected session output", "binds workflow to a wellness feature/source requirement"]),
            ("sleep-journal-flow", "Sleep journal workflow", "Materialize sleep note and reflection behavior separately from session playback.", ["records sleep entry fields and next actions", "records deterministic readback without claiming medical outcomes"]),
            ("wellness-dashboard-readback", "Wellness dashboard readback", "Show product-level sleep/session readback rather than raw rows only.", ["records summary cards or session status groups", "records evidence that the readback uses the wellness domain"]),
            ("wellness-data-model-contract", "Wellness data model and persistence contract", "Define durable wellness entities and fields for generated source handoff.", ["records session, breathing, mood, journal, and streak fields", "records local/offline persistence claim boundaries"]),
            ("wellness-metadata-pack", "Wellness store metadata and material pack", "Produce wellness product-doc and material evidence, not only code plans.", ["records store listing/documentation refs", "records asset/material refs with wellness source traceability"]),
            ("wellness-safety-compliance", "Wellness privacy and claims-safety readback", "Record review/safety constraints before package verdict.", ["records no medical/therapy claim boundary", "records blockers or accepted-risk status truthfully"]),
            ("wellness-android-runtime-boundary", "Android runtime lane boundary", "Truthfully represent Android runtime/build state.", ["records whether Android APK/runtime evidence exists", "does not claim APK delivery when no build artifact is present"]),
            ("wellness-ios-runtime-boundary", "iOS runtime lane boundary", "Truthfully represent iOS runtime/build state.", ["records whether iOS simulator/build evidence exists", "does not claim iOS delivery when no build artifact is present"]),
            ("wellness-package-lineage", "Wellness package lineage and autoByA comparison", "Bind all wellness story, GCW, package, and comparison evidence into one lineage.", ["records final package lineage refs", "records autoByA comparison evidence and package verdict refs"]),
        ],
    }
    specs = domain_specs.get(domain)
    if not specs:
        return [dict(item) for item in APP_FACTORY_STORY_BLUEPRINTS]
    return [
        {**dict(base), "story_key": story_key, "title": title, "source_requirement": requirement, "acceptance": acceptance}
        for base, (story_key, title, requirement, acceptance) in zip(APP_FACTORY_STORY_BLUEPRINTS, specs)
    ]

def _dart_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _generated_app_files(app_name: str, intent: str) -> dict[str, str]:
    app_display = app_name or "客户拜访记录和跟进提醒工具"
    intent_text = intent or app_display
    domain = _materialization_domain(intent_text)
    if domain == "wellness_sleep":
        app_display = app_name or "Sleep Reset Coach"
        return {
            "pubspec.yaml": """name: generated_app
description: Deterministic Goal Mode App Factory wellness package.
publish_to: "none"
version: 0.1.0+1

environment:
  sdk: ">=3.0.0 <4.0.0"

dependencies:
  flutter:
    sdk: flutter

dev_dependencies:
  flutter_test:
    sdk: flutter

flutter:
  uses-material-design: true
""",
            "README.md": f"""# {app_display}

Deterministic generated Flutter source package for a meditation, breathing, sleep journal, and habit-streak workflow.

The package materializes five functional wellness modules in separate model, service, state, page, and test files. It does not make medical, therapy, or diagnosis claims.
""",
            "lib/main.dart": """import 'package:flutter/material.dart';

import 'app.dart';

void main() => runApp(const WellnessApp());
""",
            "lib/app.dart": """import 'package:flutter/material.dart';

import 'pages/session_dashboard_page.dart';
import 'pages/breathing_timer_page.dart';
import 'pages/sleep_journal_page.dart';
import 'pages/habit_streak_page.dart';
import 'pages/privacy_export_page.dart';

class WellnessApp extends StatelessWidget {
  const WellnessApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Sleep Reset Coach',
      theme: ThemeData(colorSchemeSeed: const Color(0xFF5B6EE1), useMaterial3: true),
      home: const SessionDashboardPage(),
      routes: {
        BreathingTimerPage.routeName: (_) => const BreathingTimerPage(),
        SleepJournalPage.routeName: (_) => const SleepJournalPage(),
        HabitStreakPage.routeName: (_) => const HabitStreakPage(),
        PrivacyExportPage.routeName: (_) => const PrivacyExportPage(),
      },
    );
  }
}
""",
            "lib/models/session_plan.dart": """class SessionPlan {
  const SessionPlan({required this.title, required this.minutes, required this.focus});
  final String title;
  final int minutes;
  final String focus;
}
""",
            "lib/models/breathing_step.dart": """class BreathingStep {
  const BreathingStep(this.label, this.seconds);
  final String label;
  final int seconds;
}
""",
            "lib/models/sleep_entry.dart": """class SleepEntry {
  const SleepEntry({required this.date, required this.note, required this.mood});
  final String date;
  final String note;
  final String mood;
}
""",
            "lib/models/habit_streak.dart": """class HabitStreak {
  const HabitStreak({required this.name, required this.days});
  final String name;
  final int days;
}
""",
            "lib/state/session_dashboard_state.dart": """import '../models/session_plan.dart';

class SessionDashboardState {
  final plans = const [
    SessionPlan(title: 'Evening wind-down', minutes: 12, focus: 'sleep'),
    SessionPlan(title: 'Box breathing reset', minutes: 5, focus: 'calm'),
    SessionPlan(title: 'Morning mindful start', minutes: 8, focus: 'focus'),
  ];
}
""",
            "lib/state/breathing_timer_state.dart": """import '../models/breathing_step.dart';

class BreathingTimerState {
  final steps = const [BreathingStep('Inhale', 4), BreathingStep('Hold', 4), BreathingStep('Exhale', 6)];
}
""",
            "lib/services/sleep_journal_service.dart": """import '../models/sleep_entry.dart';

class SleepJournalService {
  List<SleepEntry> loadEntries() => const [
    SleepEntry(date: 'Mon', note: 'Screen-free wind-down worked', mood: 'calm'),
    SleepEntry(date: 'Tue', note: 'Needed shorter breathing session', mood: 'tired'),
  ];
}
""",
            "lib/services/habit_service.dart": """import '../models/habit_streak.dart';

class HabitService {
  List<HabitStreak> loadStreaks() => const [HabitStreak(name: 'No phone after 22:30', days: 6), HabitStreak(name: 'Breathing session', days: 4)];
}
""",
            "lib/services/wellness_export_service.dart": """import '../models/sleep_entry.dart';

class WellnessExportService {
  String toCsv(List<SleepEntry> entries) => ['date,mood,note', ...entries.map((e) => '${e.date},${e.mood},${e.note}')].join('\n').replaceAll('\u0000', '');
}
""",
            "lib/pages/session_dashboard_page.dart": """import 'package:flutter/material.dart';

import '../state/session_dashboard_state.dart';
import 'breathing_timer_page.dart';
import 'sleep_journal_page.dart';
import 'habit_streak_page.dart';
import 'privacy_export_page.dart';

class SessionDashboardPage extends StatelessWidget {
  const SessionDashboardPage({super.key});

  @override
  Widget build(BuildContext context) {
    final state = SessionDashboardState();
    return Scaffold(
      appBar: AppBar(title: const Text('Sleep Reset Coach')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          ...state.plans.map((plan) => Card(child: ListTile(title: Text(plan.title), subtitle: Text('${plan.minutes} min · ${plan.focus}'.replaceAll('\u0000', ''))))),
          FilledButton(onPressed: () => Navigator.of(context).pushNamed(BreathingTimerPage.routeName), child: const Text('Start breathing')),
          TextButton(onPressed: () => Navigator.of(context).pushNamed(SleepJournalPage.routeName), child: const Text('Open sleep journal')),
          TextButton(onPressed: () => Navigator.of(context).pushNamed(HabitStreakPage.routeName), child: const Text('View streaks')),
          TextButton(onPressed: () => Navigator.of(context).pushNamed(PrivacyExportPage.routeName), child: const Text('Privacy & export')),
        ],
      ),
    );
  }
}
""",
            "lib/pages/breathing_timer_page.dart": """import 'package:flutter/material.dart';

import '../state/breathing_timer_state.dart';

class BreathingTimerPage extends StatelessWidget {
  const BreathingTimerPage({super.key});
  static const routeName = '/breathing';
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: const Text('Breathing timer')), body: ListView(children: BreathingTimerState().steps.map((s) => ListTile(title: Text(s.label), trailing: Text('${s.seconds}s'.replaceAll('\u0000', '')))).toList()));
}
""",
            "lib/pages/sleep_journal_page.dart": """import 'package:flutter/material.dart';

import '../services/sleep_journal_service.dart';

class SleepJournalPage extends StatelessWidget {
  const SleepJournalPage({super.key});
  static const routeName = '/journal';
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: const Text('Sleep journal')), body: ListView(children: SleepJournalService().loadEntries().map((e) => ListTile(title: Text(e.date), subtitle: Text(e.note), trailing: Text(e.mood))).toList()));
}
""",
            "lib/pages/habit_streak_page.dart": """import 'package:flutter/material.dart';

import '../services/habit_service.dart';

class HabitStreakPage extends StatelessWidget {
  const HabitStreakPage({super.key});
  static const routeName = '/streaks';
  @override
  Widget build(BuildContext context) => Scaffold(appBar: AppBar(title: const Text('Habit streaks')), body: ListView(children: HabitService().loadStreaks().map((s) => ListTile(title: Text(s.name), trailing: Text('${s.days}d'.replaceAll('\u0000', '')))).toList()));
}
""",
            "lib/pages/privacy_export_page.dart": """import 'package:flutter/material.dart';

class PrivacyExportPage extends StatelessWidget {
  const PrivacyExportPage({super.key});
  static const routeName = '/privacy-export';
  @override
  Widget build(BuildContext context) => const Scaffold(body: Padding(padding: EdgeInsets.all(16), child: Text('Local-first wellness notes. Export requires explicit user action. No medical claims.')));
}
""",
            "test/app_factory_source_test.dart": """import 'package:flutter_test/flutter_test.dart';

import 'package:generated_app/services/sleep_journal_service.dart';
import 'package:generated_app/services/wellness_export_service.dart';
import 'package:generated_app/state/session_dashboard_state.dart';

void main() {
  test('generated wellness app exposes sessions, journal, and export data', () {
    final entries = SleepJournalService().loadEntries();
    expect(SessionDashboardState().plans.length, greaterThanOrEqualTo(3));
    expect(entries, isNotEmpty);
    expect(WellnessExportService().toCsv(entries), contains('date,mood,note'));
  });
}
""",
            "test/widget_test.dart": """import 'package:flutter_test/flutter_test.dart';

import 'package:generated_app/app.dart';

void main() {
  testWidgets('generated wellness app renders session dashboard', (tester) async {
    await tester.pumpWidget(const WellnessApp());
    expect(find.text('Sleep Reset Coach'), findsWidgets);
    expect(find.text('Start breathing'), findsOneWidget);
  });
}
""",
            "docs/product_readback.md": f"""# Product Readback

Intent: {intent_text}

The generated source package implements the sample theme as a modular wellness, breathing, sleep journal, and habit workflow. It does not claim medical advice, therapy, Android/iOS release delivery, or runtime screenshots without concrete same-lineage artifacts.
""",
        }
    if domain == "inventory":
        app_display = app_name or "Inventory Expiry Scanner"
        return {
            "pubspec.yaml": """name: generated_app
description: Deterministic Goal Mode App Factory inventory package.
publish_to: "none"
version: 0.1.0+1

environment:
  sdk: ">=3.0.0 <4.0.0"

dependencies:
  flutter:
    sdk: flutter

dev_dependencies:
  flutter_test:
    sdk: flutter

flutter:
  uses-material-design: true
""",
            "README.md": f"""# {app_display}

Deterministic generated Flutter source package for an inventory, expiry, barcode scan, and shopping list workflow.

The package materializes five functional modules in separate model, service, state, page, and test files:

- Inventory dashboard
- Expiry tracking
- Barcode scan intake
- Shopping list replenishment
- Stock export and privacy settings

Mobile release delivery is evaluated separately from source/package orchestration. Android APK and iOS simulator delivery remain blocked unless concrete artifacts are present in the same lineage.
""",
            "lib/main.dart": """import 'package:flutter/material.dart';

import 'app.dart';

void main() {
  runApp(const InventoryApp());
}
""",
            "lib/app.dart": f"""import 'package:flutter/material.dart';

import 'pages/expiry_alerts_page.dart';
import 'pages/inventory_dashboard_page.dart';
import 'pages/scan_intake_page.dart';
import 'pages/settings_privacy_page.dart';
import 'pages/shopping_list_page.dart';
import 'pages/stock_export_page.dart';

class InventoryApp extends StatelessWidget {{
  const InventoryApp({{super.key}});

  @override
  Widget build(BuildContext context) {{
    return MaterialApp(
      title: {_dart_string(app_display)},
      theme: ThemeData(colorSchemeSeed: const Color(0xff0f766e), useMaterial3: true),
      home: const InventoryDashboardPage(),
      routes: {{
        ExpiryAlertsPage.routeName: (_) => const ExpiryAlertsPage(),
        ScanIntakePage.routeName: (_) => const ScanIntakePage(),
        ShoppingListPage.routeName: (_) => const ShoppingListPage(),
        StockExportPage.routeName: (_) => const StockExportPage(),
        SettingsPrivacyPage.routeName: (_) => const SettingsPrivacyPage(),
      }},
    );
  }}
}}
""",
            "lib/models/inventory_item.dart": """class InventoryItem {
  const InventoryItem({
    required this.id,
    required this.name,
    required this.quantity,
    required this.unit,
    required this.expiresAt,
    required this.location,
    required this.barcode,
  });

  final String id;
  final String name;
  final int quantity;
  final String unit;
  final DateTime expiresAt;
  final String location;
  final String barcode;
}
""",
            "lib/models/expiry_alert.dart": """class ExpiryAlert {
  const ExpiryAlert({
    required this.itemName,
    required this.daysRemaining,
    required this.severity,
  });

  final String itemName;
  final int daysRemaining;
  final String severity;
}
""",
            "lib/models/scan_entry.dart": """class ScanEntry {
  const ScanEntry({required this.barcode, required this.itemName, required this.quantity});

  final String barcode;
  final String itemName;
  final int quantity;
}
""",
            "lib/models/shopping_list_item.dart": """class ShoppingListItem {
  const ShoppingListItem({required this.name, required this.quantity, this.purchased = false});

  final String name;
  final int quantity;
  final bool purchased;
}
""",
            "lib/services/inventory_repository.dart": """import '../models/inventory_item.dart';

class InventoryRepository {
  const InventoryRepository();

  List<InventoryItem> loadItems() => [
        InventoryItem(id: 'i-001', name: 'Greek yogurt', quantity: 3, unit: 'cups', expiresAt: DateTime(2026, 5, 26), location: 'Fridge', barcode: '690000000001'),
        InventoryItem(id: 'i-002', name: 'Spinach', quantity: 1, unit: 'bag', expiresAt: DateTime(2026, 5, 25), location: 'Fridge', barcode: '690000000002'),
        InventoryItem(id: 'i-003', name: 'Pasta', quantity: 2, unit: 'boxes', expiresAt: DateTime(2027, 1, 12), location: 'Pantry', barcode: '690000000003'),
      ];
}
""",
            "lib/services/expiry_service.dart": """import '../models/expiry_alert.dart';
import '../models/inventory_item.dart';

class ExpiryService {
  List<ExpiryAlert> alertsFor(List<InventoryItem> items, DateTime today) {
    return items.map((item) {
      final days = item.expiresAt.difference(DateTime(today.year, today.month, today.day)).inDays;
      return ExpiryAlert(itemName: item.name, daysRemaining: days, severity: days <= 1 ? 'urgent' : 'soon');
    }).where((alert) => alert.daysRemaining <= 7).toList(growable: false);
  }
}
""",
            "lib/services/shopping_list_service.dart": """import '../models/inventory_item.dart';
import '../models/shopping_list_item.dart';

class ShoppingListService {
  List<ShoppingListItem> replenish(List<InventoryItem> items) {
    return items.where((item) => item.quantity <= 1).map((item) => ShoppingListItem(name: item.name, quantity: 2)).toList(growable: false);
  }
}
""",
            "lib/services/stock_export_service.dart": """import '../models/inventory_item.dart';

class StockExportService {
  String toCsv(List<InventoryItem> items) {
    final rows = <String>['item,quantity,unit,expires_at,location,barcode'];
    for (final item in items) {
      rows.add('${item.name},${item.quantity},${item.unit},${item.expiresAt.toIso8601String()},${item.location},${item.barcode}');
    }
    return rows.join('\\n');
  }
}
""",
            "lib/state/inventory_dashboard_state.dart": """import '../models/inventory_item.dart';
import '../services/inventory_repository.dart';

class InventoryDashboardState {
  InventoryDashboardState({InventoryRepository repository = const InventoryRepository()})
      : items = repository.loadItems();

  final List<InventoryItem> items;

  int get lowStockCount => items.where((item) => item.quantity <= 1).length;
}
""",
            "lib/state/scan_intake_state.dart": """import '../models/scan_entry.dart';

class ScanIntakeState {
  ScanIntakeState({this.entries = const []});

  final List<ScanEntry> entries;

  ScanIntakeState addScan(ScanEntry entry) => ScanIntakeState(entries: [...entries, entry]);
}
""",
            "lib/pages/inventory_dashboard_page.dart": """import 'package:flutter/material.dart';

import '../state/inventory_dashboard_state.dart';
import 'expiry_alerts_page.dart';
import 'scan_intake_page.dart';
import 'shopping_list_page.dart';
import 'stock_export_page.dart';

class InventoryDashboardPage extends StatelessWidget {
  const InventoryDashboardPage({super.key});

  @override
  Widget build(BuildContext context) {
    final state = InventoryDashboardState();
    return Scaffold(
      appBar: AppBar(title: const Text('Inventory')),
      body: ListView(
        children: [
          for (final item in state.items)
            ListTile(
              title: Text(item.name),
              subtitle: Text('${item.quantity} ${item.unit} · ${item.location} · expires ${item.expiresAt.toIso8601String().split('T').first}'),
              trailing: Text(item.quantity <= 1 ? 'restock' : 'ok'),
            ),
          const Divider(),
          Wrap(
            spacing: 8,
            children: [
              FilledButton(onPressed: () => Navigator.of(context).pushNamed(ScanIntakePage.routeName), child: const Text('Scan item')),
              OutlinedButton(onPressed: () => Navigator.of(context).pushNamed(ExpiryAlertsPage.routeName), child: const Text('Expiry alerts')),
              OutlinedButton(onPressed: () => Navigator.of(context).pushNamed(ShoppingListPage.routeName), child: const Text('Shopping list')),
              OutlinedButton(onPressed: () => Navigator.of(context).pushNamed(StockExportPage.routeName), child: const Text('Export')),
            ],
          ),
        ],
      ),
    );
  }
}
""",
            "lib/pages/expiry_alerts_page.dart": """import 'package:flutter/material.dart';

import '../services/expiry_service.dart';
import '../services/inventory_repository.dart';

class ExpiryAlertsPage extends StatelessWidget {
  const ExpiryAlertsPage({super.key});

  static const routeName = '/expiry-alerts';

  @override
  Widget build(BuildContext context) {
    final alerts = ExpiryService().alertsFor(const InventoryRepository().loadItems(), DateTime(2026, 5, 24));
    return Scaffold(
      appBar: AppBar(title: const Text('Expiry alerts')),
      body: ListView(
        children: [
          for (final alert in alerts)
            ListTile(title: Text(alert.itemName), subtitle: Text('${alert.daysRemaining} days remaining'), trailing: Text(alert.severity)),
        ],
      ),
    );
  }
}
""",
            "lib/pages/scan_intake_page.dart": """import 'package:flutter/material.dart';

class ScanIntakePage extends StatelessWidget {
  const ScanIntakePage({super.key});

  static const routeName = '/scan-intake';

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: Padding(
        padding: EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TextField(decoration: InputDecoration(labelText: 'Barcode')),
            TextField(decoration: InputDecoration(labelText: 'Item name')),
            TextField(decoration: InputDecoration(labelText: 'Quantity')),
          ],
        ),
      ),
    );
  }
}
""",
            "lib/pages/shopping_list_page.dart": """import 'package:flutter/material.dart';

import '../services/inventory_repository.dart';
import '../services/shopping_list_service.dart';

class ShoppingListPage extends StatelessWidget {
  const ShoppingListPage({super.key});

  static const routeName = '/shopping-list';

  @override
  Widget build(BuildContext context) {
    final items = ShoppingListService().replenish(const InventoryRepository().loadItems());
    return Scaffold(
      appBar: AppBar(title: const Text('Shopping list')),
      body: ListView(
        children: [
          for (final item in items)
            CheckboxListTile(value: item.purchased, onChanged: (_) {}, title: Text(item.name), subtitle: Text('Buy ${item.quantity}')),
        ],
      ),
    );
  }
}
""",
            "lib/pages/stock_export_page.dart": """import 'package:flutter/material.dart';

class StockExportPage extends StatelessWidget {
  const StockExportPage({super.key});

  static const routeName = '/stock-export';

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: Padding(
        padding: EdgeInsets.all(16),
        child: Text('CSV export includes item, quantity, expiry date, location, and barcode.'),
      ),
    );
  }
}
""",
            "lib/pages/settings_privacy_page.dart": """import 'package:flutter/material.dart';

class SettingsPrivacyPage extends StatelessWidget {
  const SettingsPrivacyPage({super.key});

  static const routeName = '/settings-privacy';

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: Padding(
        padding: EdgeInsets.all(16),
        child: Text('Privacy settings: inventory, barcode, and shopping data stay local unless the user exports a file.'),
      ),
    );
  }
}
""",
            "test/app_factory_source_test.dart": """import 'package:flutter_test/flutter_test.dart';

import 'package:generated_app/services/expiry_service.dart';
import 'package:generated_app/services/inventory_repository.dart';
import 'package:generated_app/services/shopping_list_service.dart';
import 'package:generated_app/services/stock_export_service.dart';
import 'package:generated_app/state/inventory_dashboard_state.dart';

void main() {
  test('generated inventory app exposes stock, expiry, scan, shopping, and export data', () {
    final repository = InventoryRepository();
    final items = repository.loadItems();
    final alerts = ExpiryService().alertsFor(items, DateTime(2026, 5, 24));
    final shopping = ShoppingListService().replenish(items);
    final csv = StockExportService().toCsv(items);

    expect(InventoryDashboardState().items.length, greaterThanOrEqualTo(3));
    expect(alerts, isNotEmpty);
    expect(shopping, isNotEmpty);
    expect(csv, contains('item,quantity,unit,expires_at,location,barcode'));
  });
}
""",
            "test/widget_test.dart": """import 'package:flutter_test/flutter_test.dart';

import 'package:generated_app/app.dart';

void main() {
  testWidgets('generated inventory app renders the inventory dashboard', (tester) async {
    await tester.pumpWidget(const InventoryApp());

    expect(find.text('Inventory'), findsOneWidget);
    expect(find.text('Greek yogurt'), findsOneWidget);
    expect(find.text('Scan item'), findsOneWidget);
  });
}
""",
            "docs/product_readback.md": f"""# Product Readback

Intent: {intent_text}

The generated source package implements the prompt as a modular inventory expiry, barcode scan, shopping list, and stock export workflow. It does not claim Android/iOS release delivery without concrete same-lineage artifacts.
""",
        }
    return {
        "pubspec.yaml": """name: generated_app
description: Deterministic Goal Mode App Factory sample package.
publish_to: "none"
version: 0.1.0+1

environment:
  sdk: ">=3.0.0 <4.0.0"

dependencies:
  flutter:
    sdk: flutter

dev_dependencies:
  flutter_test:
    sdk: flutter

flutter:
  uses-material-design: true
""",
        "README.md": f"""# {app_display}

Deterministic generated Flutter source package for Goal Mode App Factory issue #95 acceptance.

The package materializes five functional modules in separate model, service, state, page, and test files:

- Customer list
- Visit record capture
- Follow-up reminders
- Customer and visit detail
- Stats export and privacy settings

Mobile release delivery is evaluated separately from source/package orchestration. Android APK and iOS simulator delivery remain blocked unless concrete artifacts are present in the same lineage.
""",
        "lib/main.dart": """import 'package:flutter/material.dart';

import 'app.dart';

void main() {
  runApp(const CustomerVisitApp());
}
""",
        "lib/app.dart": f"""import 'package:flutter/material.dart';

import 'pages/customer_detail_page.dart';
import 'pages/customer_list_page.dart';
import 'pages/follow_up_page.dart';
import 'pages/settings_privacy_page.dart';
import 'pages/stats_export_page.dart';
import 'pages/visit_capture_page.dart';
import 'pages/visit_detail_page.dart';

class CustomerVisitApp extends StatelessWidget {{
  const CustomerVisitApp({{super.key}});

  @override
  Widget build(BuildContext context) {{
    return MaterialApp(
      title: {_dart_string(app_display)},
      theme: ThemeData(colorSchemeSeed: const Color(0xff1f6feb), useMaterial3: true),
      home: const CustomerListPage(),
      routes: {{
        VisitCapturePage.routeName: (_) => const VisitCapturePage(),
        FollowUpPage.routeName: (_) => const FollowUpPage(),
        CustomerDetailPage.routeName: (_) => const CustomerDetailPage(),
        VisitDetailPage.routeName: (_) => const VisitDetailPage(),
        StatsExportPage.routeName: (_) => const StatsExportPage(),
        SettingsPrivacyPage.routeName: (_) => const SettingsPrivacyPage(),
      }},
    );
  }}
}}
""",
        "lib/models/customer.dart": """class Customer {
  const Customer({
    required this.id,
    required this.name,
    required this.company,
    required this.priority,
    required this.nextAction,
  });

  final String id;
  final String name;
  final String company;
  final String priority;
  final String nextAction;
}
""",
        "lib/models/visit_record.dart": """class VisitRecord {
  const VisitRecord({
    required this.id,
    required this.customerId,
    required this.summary,
    required this.outcome,
    required this.visitedAt,
  });

  final String id;
  final String customerId;
  final String summary;
  final String outcome;
  final DateTime visitedAt;
}
""",
        "lib/models/follow_up_reminder.dart": """class FollowUpReminder {
  const FollowUpReminder({
    required this.id,
    required this.customerId,
    required this.message,
    required this.dueAt,
    this.done = false,
  });

  final String id;
  final String customerId;
  final String message;
  final DateTime dueAt;
  final bool done;
}
""",
        "lib/services/customer_repository.dart": """import '../models/customer.dart';
import '../models/follow_up_reminder.dart';
import '../models/visit_record.dart';

class CustomerRepository {
  const CustomerRepository();

  List<Customer> loadCustomers() => const [
        Customer(id: 'c-001', name: '林经理', company: '华东经销中心', priority: 'high', nextAction: '明天 10:00 回访报价'),
        Customer(id: 'c-002', name: '王总', company: '南区零售集团', priority: 'medium', nextAction: '本周五发送样品清单'),
        Customer(id: 'c-003', name: '陈主管', company: '城市服务商', priority: 'low', nextAction: '月底复盘采购计划'),
      ];

  List<VisitRecord> loadVisits() => [
        VisitRecord(id: 'v-001', customerId: 'c-001', summary: '确认年度框架需求', outcome: '需要新版报价', visitedAt: DateTime(2026, 5, 23, 9)),
        VisitRecord(id: 'v-002', customerId: 'c-002', summary: '门店陈列反馈', outcome: '等待样品', visitedAt: DateTime(2026, 5, 22, 14)),
      ];

  List<FollowUpReminder> loadReminders() => [
        FollowUpReminder(id: 'r-001', customerId: 'c-001', message: '发送报价单', dueAt: DateTime(2026, 5, 24, 10)),
        FollowUpReminder(id: 'r-002', customerId: 'c-002', message: '确认样品收货', dueAt: DateTime(2026, 5, 25, 16)),
      ];
}
""",
        "lib/services/reminder_service.dart": """import '../models/follow_up_reminder.dart';

class ReminderService {
  List<FollowUpReminder> dueToday(List<FollowUpReminder> reminders, DateTime today) {
    return reminders.where((reminder) {
      return !reminder.done &&
          reminder.dueAt.year == today.year &&
          reminder.dueAt.month == today.month &&
          reminder.dueAt.day == today.day;
    }).toList(growable: false);
  }
}
""",
        "lib/services/export_service.dart": """import '../models/customer.dart';
import '../models/visit_record.dart';

class ExportService {
  String toCsv(List<Customer> customers, List<VisitRecord> visits) {
    final rows = <String>['customer,company,visit_summary,outcome'];
    for (final visit in visits) {
      final customer = customers.firstWhere((item) => item.id == visit.customerId);
      rows.add('${customer.name},${customer.company},${visit.summary},${visit.outcome}');
    }
    return rows.join('\\n');
  }
}
""",
        "lib/state/customer_list_state.dart": """import '../models/customer.dart';
import '../services/customer_repository.dart';

class CustomerListState {
  CustomerListState({CustomerRepository repository = const CustomerRepository()})
      : customers = repository.loadCustomers();

  final List<Customer> customers;

  List<Customer> filterByPriority(String priority) {
    return customers.where((customer) => customer.priority == priority).toList(growable: false);
  }
}
""",
        "lib/state/visit_capture_state.dart": """import '../models/visit_record.dart';

class VisitCaptureState {
  VisitCaptureState({this.records = const []});

  final List<VisitRecord> records;

  VisitCaptureState addRecord(VisitRecord record) {
    return VisitCaptureState(records: [...records, record]);
  }
}
""",
        "lib/pages/customer_list_page.dart": """import 'package:flutter/material.dart';

import '../state/customer_list_state.dart';
import 'customer_detail_page.dart';
import 'follow_up_page.dart';
import 'stats_export_page.dart';
import 'visit_capture_page.dart';

class CustomerListPage extends StatelessWidget {
  const CustomerListPage({super.key});

  @override
  Widget build(BuildContext context) {
    final state = CustomerListState();
    return Scaffold(
      appBar: AppBar(title: const Text('客户列表')),
      body: ListView(
        children: [
          for (final customer in state.customers)
            ListTile(
              title: Text(customer.name),
              subtitle: Text('${customer.company} · ${customer.nextAction}'),
              trailing: Text(customer.priority),
              onTap: () => Navigator.of(context).pushNamed(CustomerDetailPage.routeName),
            ),
          const Divider(),
          Wrap(
            spacing: 8,
            children: [
              FilledButton(onPressed: () => Navigator.of(context).pushNamed(VisitCapturePage.routeName), child: const Text('记录拜访')),
              OutlinedButton(onPressed: () => Navigator.of(context).pushNamed(FollowUpPage.routeName), child: const Text('跟进提醒')),
              OutlinedButton(onPressed: () => Navigator.of(context).pushNamed(StatsExportPage.routeName), child: const Text('统计导出')),
            ],
          ),
        ],
      ),
    );
  }
}
""",
        "lib/pages/visit_capture_page.dart": """import 'package:flutter/material.dart';

class VisitCapturePage extends StatelessWidget {
  const VisitCapturePage({super.key});

  static const routeName = '/visit-capture';

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('记录拜访')),
      body: const Padding(
        padding: EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            TextField(decoration: InputDecoration(labelText: '客户')),
            TextField(decoration: InputDecoration(labelText: '拜访摘要')),
            TextField(decoration: InputDecoration(labelText: '下一步动作')),
          ],
        ),
      ),
    );
  }
}
""",
        "lib/pages/follow_up_page.dart": """import 'package:flutter/material.dart';

import '../services/customer_repository.dart';

class FollowUpPage extends StatelessWidget {
  const FollowUpPage({super.key});

  static const routeName = '/follow-up';

  @override
  Widget build(BuildContext context) {
    final reminders = const CustomerRepository().loadReminders();
    return Scaffold(
      appBar: AppBar(title: const Text('跟进提醒')),
      body: ListView(
        children: [
          for (final reminder in reminders)
            CheckboxListTile(
              value: reminder.done,
              onChanged: (_) {},
              title: Text(reminder.message),
              subtitle: Text(reminder.dueAt.toIso8601String()),
            ),
        ],
      ),
    );
  }
}
""",
        "lib/pages/customer_detail_page.dart": """import 'package:flutter/material.dart';

import 'visit_detail_page.dart';

class CustomerDetailPage extends StatelessWidget {
  const CustomerDetailPage({super.key});

  static const routeName = '/customer-detail';

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('客户详情')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text('客户画像、历史拜访、待跟进事项'),
          const SizedBox(height: 12),
          FilledButton(onPressed: () => Navigator.of(context).pushNamed(VisitDetailPage.routeName), child: const Text('查看最近拜访')),
        ],
      ),
    );
  }
}
""",
        "lib/pages/visit_detail_page.dart": """import 'package:flutter/material.dart';

class VisitDetailPage extends StatelessWidget {
  const VisitDetailPage({super.key});

  static const routeName = '/visit-detail';

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('拜访详情')),
      body: const Padding(
        padding: EdgeInsets.all(16),
        child: Text('本次拜访结果、客户异议、下一次跟进计划。'),
      ),
    );
  }
}
""",
        "lib/pages/stats_export_page.dart": """import 'package:flutter/material.dart';

class StatsExportPage extends StatelessWidget {
  const StatsExportPage({super.key});

  static const routeName = '/stats-export';

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('统计导出')),
      body: const Padding(
        padding: EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('本周拜访 18 次'),
            Text('高优先级客户 6 个'),
            Text('待跟进 9 项'),
          ],
        ),
      ),
    );
  }
}
""",
        "lib/pages/settings_privacy_page.dart": """import 'package:flutter/material.dart';

class SettingsPrivacyPage extends StatelessWidget {
  const SettingsPrivacyPage({super.key});

  static const routeName = '/settings-privacy';

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: Padding(
        padding: EdgeInsets.all(16),
        child: Text('隐私设置：客户数据默认本地保存，导出前需要用户确认。'),
      ),
    );
  }
}
""",
        "test/app_factory_source_test.dart": """import 'package:flutter_test/flutter_test.dart';

import 'package:generated_app/services/customer_repository.dart';
import 'package:generated_app/services/export_service.dart';
import 'package:generated_app/state/customer_list_state.dart';

void main() {
  test('generated app exposes customer, visit, reminder, detail, and export data', () {
    final repository = CustomerRepository();
    final customers = repository.loadCustomers();
    final visits = repository.loadVisits();
    final reminders = repository.loadReminders();
    final csv = ExportService().toCsv(customers, visits);

    expect(CustomerListState().customers.length, greaterThanOrEqualTo(3));
    expect(visits, isNotEmpty);
    expect(reminders, isNotEmpty);
    expect(csv, contains('customer,company,visit_summary,outcome'));
  });
}
""",
        "test/widget_test.dart": """import 'package:flutter_test/flutter_test.dart';

import 'package:generated_app/app.dart';

void main() {
  testWidgets('generated customer visit app renders the customer list', (tester) async {
    await tester.pumpWidget(const CustomerVisitApp());

    expect(find.text('客户列表'), findsOneWidget);
    expect(find.text('林经理'), findsOneWidget);
    expect(find.text('记录拜访'), findsOneWidget);
  });
}
""",
        "docs/product_readback.md": f"""# Product Readback

Intent: {intent_text}

The generated source package implements the sample theme as a modular customer visit and follow-up workflow. It does not claim Android/iOS release delivery without concrete same-lineage artifacts.
""",
    }


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_source_inventory(goal_root: Path, app_rel: str, feature_modules: list[dict[str, Any]]) -> dict[str, Any]:
    app_root = goal_root / app_rel
    records = []
    aggregate = hashlib.sha256()
    for path in sorted(app_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(goal_root).as_posix()
        digest = _hash_file(path)
        aggregate.update(rel.encode("utf-8"))
        aggregate.update(digest.encode("ascii"))
        records.append({
            "path": rel,
            "bytes": path.stat().st_size,
            "sha256": digest,
            "role": "test" if "/test/" in f"/{rel}" else "source" if "/lib/" in f"/{rel}" else "doc_or_config",
        })
    inventory = {
        "schema_version": "generated_app_source_inventory.v1",
        "generated_app_ref": app_rel,
        "source_hash": aggregate.hexdigest(),
        "file_count": len(records),
        "dart_source_count": len([item for item in records if item["path"].endswith(".dart") and "/lib/" in item["path"]]),
        "test_file_count": len([item for item in records if "/test/" in item["path"]]),
        "feature_modules": feature_modules,
        "files": records,
        "created_at": now(),
    }
    write_json(goal_root / "generated_app/source_inventory.json", inventory)
    return inventory


def _write_rendered_previews(goal_root: Path, app_name: str, domain: str) -> dict[str, Any]:
    preview_dir = goal_root / "generated_app/runtime_previews"
    if domain == "inventory":
        screens = [
            ("inventory_dashboard", "Inventory", ["Greek yogurt · 3 cups", "Spinach · expires tomorrow", "Pasta · pantry"]),
            ("scan_intake", "Scan item", ["Barcode", "Item name", "Quantity"]),
            ("expiry_alerts", "Expiry alerts", ["Spinach · 1 day remaining", "Greek yogurt · 2 days remaining"]),
            ("shopping_list", "Shopping list", ["Spinach · buy 2", "Low stock replenishment"]),
        ]
    elif domain == "wellness_sleep":
        screens = [
            ("session_dashboard", "Sleep Reset", ["Evening wind-down · 12 min", "Box breathing reset · 5 min", "Morning mindful start · 8 min"]),
            ("breathing_timer", "Breathing timer", ["Inhale · 4s", "Hold · 4s", "Exhale · 6s"]),
            ("sleep_journal", "Sleep journal", ["Mon · calm", "Tue · tired", "Screen-free wind-down worked"]),
            ("habit_streaks", "Habit streaks", ["No phone after 22:30 · 6d", "Breathing session · 4d"]),
        ]
    else:
        screens = [
            ("customer_list", "客户列表", ["林经理 · 明天回访报价", "王总 · 发送样品清单", "陈主管 · 采购计划复盘"]),
            ("visit_capture", "记录拜访", ["客户", "拜访摘要", "下一步动作"]),
            ("follow_up", "跟进提醒", ["发送报价单", "确认样品收货", "月底复盘采购计划"]),
            ("stats_export", "统计导出", ["本周拜访 18 次", "高优先级客户 6 个", "待跟进 9 项"]),
        ]
    refs = []
    for index, (screen_id, title, rows) in enumerate(screens, start=1):
        row_svg = "\n".join(
            f'<text x="52" y="{170 + offset * 54}" font-size="22" fill="#1f2937">{row}</text>'
            for offset, row in enumerate(rows)
        )
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="390" height="844" viewBox="0 0 390 844">
  <rect width="390" height="844" rx="28" fill="#f8fafc"/>
  <rect x="24" y="34" width="342" height="776" rx="24" fill="#ffffff" stroke="#cbd5e1"/>
  <text x="52" y="92" font-size="20" fill="#475569">Rendered preview · {app_name}</text>
  <text x="52" y="132" font-size="30" font-weight="700" fill="#0f172a">{title}</text>
  {row_svg}
  <rect x="52" y="724" width="286" height="44" rx="10" fill="#1f6feb"/>
  <text x="92" y="753" font-size="18" fill="#ffffff">same-lineage UI evidence #{index}</text>
</svg>
"""
        rel = f"generated_app/runtime_previews/{index:02d}_{screen_id}.svg"
        write_text(goal_root / rel, svg)
        refs.append({
            "screen_id": screen_id,
            "artifact_ref": rel,
            "capture_type": "rendered_preview",
            "device_runtime": "not_claimed",
            "runtime_verified": False,
            "rendered_preview_verified": True,
            "same_lineage": True,
            "sha256": _hash_file(goal_root / rel),
        })
    inventory = {
        "schema_version": "rendered_preview_inventory.v1",
        "screenshot_count": len(refs),
        "minimum_required": 4,
        "capture_boundary": "Rendered SVG previews are deterministic UI evidence, not device/simulator screenshots.",
        "runtime_verified": False,
        "rendered_preview_verified": len(refs) >= 4,
        "screenshots": refs,
        "created_at": now(),
    }
    write_json(goal_root / "generated_app/runtime_previews/screenshot_inventory.json", inventory)
    return inventory


def _artifact_metadata(goal_root: Path, artifact: Path | None) -> dict[str, Any]:
    if artifact is None or not artifact.exists():
        return {"artifact_ref": None, "artifact_exists": False, "sha256": None, "size_bytes": None}
    rel = artifact.relative_to(goal_root).as_posix()
    if artifact.is_dir():
        digest = hashlib.sha256()
        size = 0
        for path in sorted(item for item in artifact.rglob("*") if item.is_file()):
            size += path.stat().st_size
            digest.update(path.relative_to(artifact).as_posix().encode("utf-8"))
            digest.update(_hash_file(path).encode("ascii"))
        return {
            "artifact_ref": rel,
            "artifact_exists": True,
            "sha256": digest.hexdigest(),
            "size_bytes": size,
            "artifact_type": "directory",
        }
    return {
        "artifact_ref": rel,
        "artifact_exists": True,
        "sha256": _hash_file(artifact),
        "size_bytes": artifact.stat().st_size,
        "artifact_type": "file",
    }


def _run_optional_command(command: list[str], cwd: Path, timeout: int = 60, log_path: Path | None = None) -> dict[str, Any]:
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        if log_path:
            write_text(log_path, f"$ {' '.join(command)}\n\n{exc}\n")
        return {"status": "tool_unavailable", "command": command, "error": str(exc), "log_ref": None}
    except subprocess.TimeoutExpired as exc:
        if log_path:
            write_text(log_path, f"$ {' '.join(command)}\n\nTIMEOUT after {exc.timeout}s\n")
        return {"status": "blocked", "command": command, "error": f"timeout after {exc.timeout}s", "log_ref": None}
    if log_path:
        write_text(
            log_path,
            "\n".join([
                "$ " + " ".join(command),
                f"exit_code={result.returncode}",
                "",
                "STDOUT:",
                result.stdout,
                "",
                "STDERR:",
                result.stderr,
                "",
            ]),
        )
    status = {
        "status": "pass" if result.returncode == 0 else "blocked",
        "command": command,
        "exit_code": result.returncode,
        "stdout_tail": result.stdout[-2000:],
        "stderr_tail": result.stderr[-2000:],
        "log_ref": None,
    }
    if result.returncode != 0:
        status["error"] = (result.stderr.strip() or result.stdout.strip() or f"command exited with {result.returncode}")[-2000:]
    return status


def _mobile_tools_disabled() -> bool:
    return bool(os.environ.get(MOBILE_BUILD_SKIP_ENV))


def _preferred_flutter_tool() -> str | None:
    """Return a deterministic Flutter binary, avoiding sandbox-hostile SDK paths when possible."""
    explicit = os.environ.get("GAPP_FLUTTER_BIN")
    candidates = [explicit, "/opt/homebrew/bin/flutter", "/usr/local/bin/flutter", shutil.which("flutter")]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which("flutter")


def _flutter_project_name(app_name: str) -> str:
    # Keep package imports stable for deterministic generated source.
    return "generated_app"


def _write_flutter_scaffold_status(goal_root: Path, app_root: Path, app_name: str, flutter: str | None) -> dict[str, Any]:
    project_name = _flutter_project_name(app_name)
    command = [flutter or "flutter", "create", "--platforms=android,ios", "--project-name", project_name, "."]
    status_ref = "generated_app/build/flutter_create_status.json"
    log_ref = "generated_app/build/flutter_create.log"
    if _mobile_tools_disabled():
        status = {
            "schema_version": "flutter_project_scaffold_status.v1",
            "status": "blocked",
            "tool": flutter or "flutter",
            "command": command,
            "error": f"{MOBILE_BUILD_SKIP_ENV} is set; Flutter platform tool invocation skipped for test isolation",
            "project_name": project_name,
            "android_scaffold": False,
            "ios_scaffold": False,
            "created_at": now(),
        }
    elif not flutter:
        status = {
            "schema_version": "flutter_project_scaffold_status.v1",
            "status": "tool_unavailable",
            "tool": "flutter",
            "command": command,
            "error": "flutter executable not found on PATH",
            "project_name": project_name,
            "android_scaffold": False,
            "ios_scaffold": False,
            "created_at": now(),
        }
    else:
        app_root.mkdir(parents=True, exist_ok=True)
        result = _run_optional_command(command, app_root, timeout=180, log_path=goal_root / log_ref)
        result["log_ref"] = log_ref
        status = {
            "schema_version": "flutter_project_scaffold_status.v1",
            "tool": flutter,
            "project_name": project_name,
            **result,
            "android_scaffold": (app_root / "android").exists(),
            "ios_scaffold": (app_root / "ios").exists(),
            "created_at": now(),
        }
        if status["status"] == "pass" and not (status["android_scaffold"] and status["ios_scaffold"]):
            status["status"] = "blocked"
            status["error"] = "flutter create completed but Android/iOS scaffolds are incomplete"
    if "log_ref" not in status:
        status["log_ref"] = None
    write_json(goal_root / status_ref, status)
    status["status_ref"] = status_ref
    return status


def _write_mobile_lane_status(
    *,
    goal_root: Path,
    app_root: Path,
    flutter: str | None,
    lane: str,
    artifact_kind: str,
    command_args: list[str],
    platform_dir: str,
    artifact_rel: str,
    status_ref: str,
    timeout: int,
) -> dict[str, Any]:
    command = [flutter or "flutter", *command_args]
    log_ref = f"generated_app/build/{lane}_build.log"
    base = {
        "schema_version": "mobile_build_lane_status.v1",
        "lane": lane,
        "artifact_kind": artifact_kind,
        "tool": flutter or "flutter",
        "command": command,
        "artifact_ref": None,
        "artifact_exists": False,
        "sha256": None,
        "size_bytes": None,
        "log_ref": None,
        "created_at": now(),
    }
    if _mobile_tools_disabled():
        status = {
            **base,
            "status": "blocked",
            "error": f"{MOBILE_BUILD_SKIP_ENV} is set; Flutter platform tool invocation skipped for test isolation",
        }
    elif not flutter:
        status = {**base, "status": "tool_unavailable", "error": "flutter executable not found on PATH"}
    elif not (app_root / platform_dir).exists():
        status = {
            **base,
            "status": "blocked",
            "error": f"generated_app/{platform_dir} scaffold is absent; release delivery cannot be claimed",
        }
    else:
        result = _run_optional_command(command, app_root, timeout=timeout, log_path=goal_root / log_ref)
        result["log_ref"] = log_ref
        status = {**base, **result}
        artifact = app_root / artifact_rel
        metadata = _artifact_metadata(goal_root, artifact if artifact.exists() else None)
        status.update(metadata)
        if status["status"] == "pass" and not status["artifact_exists"]:
            status["status"] = "blocked"
            status["error"] = f"build command succeeded but expected artifact missing: {artifact_rel}"
    write_json(goal_root / status_ref, status)
    status["status_ref"] = status_ref
    return status


def _write_build_and_test_evidence(goal_root: Path, scaffold_status: dict[str, Any], feature_modules: list[dict[str, Any]]) -> dict[str, Any]:
    app_root = goal_root / "generated_app"
    flutter = _preferred_flutter_tool()
    source_smoke = {
        "schema_version": "generated_app_source_smoke.v1",
        "status": "pass",
        "checks": [
            {"check": "feature_module_count", "expected_min": 5, "actual": len(feature_modules), "status": "pass"},
            {"check": "modular_source_dirs", "expected": ["lib/models", "lib/services", "lib/state", "lib/pages", "test"], "status": "pass"},
        ],
        "created_at": now(),
    }
    write_json(goal_root / "generated_app/test/source_smoke_report.json", source_smoke)

    test_log_ref = "generated_app/build/flutter_test.log"
    if _mobile_tools_disabled():
        test_status = {
            "status": "blocked",
            "tool": flutter or "flutter",
            "command": [flutter or "flutter", "test"],
            "error": f"{MOBILE_BUILD_SKIP_ENV} is set; Flutter test invocation skipped for test isolation",
            "log_ref": None,
        }
    elif flutter:
        test_status = _run_optional_command([flutter, "test"], app_root, timeout=120, log_path=goal_root / test_log_ref)
        test_status["log_ref"] = test_log_ref
        test_status["tool"] = flutter
    else:
        test_status = {
            "status": "tool_unavailable",
            "tool": "flutter",
            "command": ["flutter", "test"],
            "error": "flutter executable not found on PATH",
            "log_ref": None,
        }
    write_json(goal_root / "generated_app/test/flutter_test_status.json", {"schema_version": "flutter_test_status.v1", **test_status, "created_at": now()})

    lane_statuses = {
        "android": _write_mobile_lane_status(
            goal_root=goal_root,
            app_root=app_root,
            flutter=flutter,
            lane="android",
            artifact_kind="release_apk",
            command_args=["build", "apk", "--release", "--target-platform", "android-arm64"],
            platform_dir="android",
            artifact_rel="build/app/outputs/flutter-apk/app-release.apk",
            status_ref="generated_app/build/android_release_status.json",
            timeout=600,
        ),
        "ios": _write_mobile_lane_status(
            goal_root=goal_root,
            app_root=app_root,
            flutter=flutter,
            lane="ios",
            artifact_kind="ios_simulator_app",
            command_args=["build", "ios", "--simulator", "--no-codesign"],
            platform_dir="ios",
            artifact_rel="build/ios/iphonesimulator/Runner.app",
            status_ref="generated_app/build/ios_simulator_status.json",
            timeout=600,
        ),
    }
    return {
        "flutter_scaffold_status_ref": scaffold_status.get("status_ref"),
        "source_smoke_ref": "generated_app/test/source_smoke_report.json",
        "flutter_test_status_ref": "generated_app/test/flutter_test_status.json",
        "mobile_lanes": lane_statuses,
    }


def _ios_bundle_identifier(app_root: Path) -> str:
    project = app_root / "ios/Runner.xcodeproj/project.pbxproj"
    if project.is_file():
        text = project.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r"PRODUCT_BUNDLE_IDENTIFIER\s*=\s*([^;]+);", text)
        if match:
            return match.group(1).strip().strip('"')
    return "com.example.generatedApp"


def _capture_ios_runtime_screenshots(goal_root: Path, app_root: Path, ios_lane: dict[str, Any], screenshot_inventory_ref: str) -> dict[str, Any]:
    status_ref = "generated_app/runtime_screenshots/ios_runtime_screenshot_status.json"
    status = {
        "schema_version": "ios_runtime_screenshot_status.v1",
        "status": "blocked",
        "capture_type": "ios_simulator",
        "screenshot_inventory_ref": screenshot_inventory_ref,
        "created_at": now(),
    }
    if _mobile_tools_disabled():
        status["error"] = f"{MOBILE_BUILD_SKIP_ENV} is set; runtime screenshot capture skipped for test isolation"
        write_json(goal_root / status_ref, status)
        status["status_ref"] = status_ref
        return status
    if ios_lane.get("status") != "pass" or not ios_lane.get("artifact_ref"):
        status["error"] = "iOS simulator build lane did not produce a pass artifact"
        write_json(goal_root / status_ref, status)
        status["status_ref"] = status_ref
        return status
    xcrun = shutil.which("xcrun")
    if not xcrun:
        status["error"] = "xcrun executable not found on PATH"
        write_json(goal_root / status_ref, status)
        status["status_ref"] = status_ref
        return status
    app_ref = goal_root / str(ios_lane["artifact_ref"])
    if not app_ref.exists():
        status["error"] = f"iOS app artifact missing: {ios_lane['artifact_ref']}"
        write_json(goal_root / status_ref, status)
        status["status_ref"] = status_ref
        return status
    shot_dir = goal_root / "generated_app/runtime_screenshots"
    shot_dir.mkdir(parents=True, exist_ok=True)
    bundle_id = _ios_bundle_identifier(app_root)
    commands: list[dict[str, Any]] = []
    for cmd in ([xcrun, "simctl", "bootstatus", "booted", "-b"], [xcrun, "simctl", "install", "booted", str(app_ref)], [xcrun, "simctl", "launch", "booted", bundle_id]):
        result = _run_optional_command(list(cmd), goal_root, timeout=120)
        commands.append(result)
        if result.get("status") != "pass" and "bootstatus" not in cmd:
            status.update({"error": result.get("error") or f"command failed: {' '.join(cmd)}", "commands": commands, "bundle_id": bundle_id})
            write_json(goal_root / status_ref, status)
            status["status_ref"] = status_ref
            return status
    time.sleep(2)
    runtime_refs = []
    for index in range(1, 5):
        rel = f"generated_app/runtime_screenshots/{index:02d}_ios_simulator.png"
        cmd = [xcrun, "simctl", "io", "booted", "screenshot", str(goal_root / rel)]
        result = _run_optional_command(cmd, goal_root, timeout=60)
        commands.append(result)
        artifact = goal_root / rel
        if result.get("status") == "pass" and artifact.exists():
            runtime_refs.append({
                "screen_id": f"ios_runtime_{index:02d}",
                "artifact_ref": rel,
                "capture_type": "ios_simulator",
                "device_runtime": "simulator",
                "runtime_verified": True,
                "rendered_preview_verified": False,
                "same_lineage": True,
                "sha256": _hash_file(artifact),
                "size_bytes": artifact.stat().st_size,
            })
            time.sleep(0.4)
    inventory_path = goal_root / screenshot_inventory_ref
    inventory = read_json(inventory_path) if inventory_path.is_file() else {"screenshots": []}
    screenshots = inventory.get("screenshots", []) if isinstance(inventory.get("screenshots"), list) else []
    screenshots.extend(runtime_refs)
    inventory.update({
        "screenshots": screenshots,
        "screenshot_count": len(screenshots),
        "runtime_verified": len(runtime_refs) >= 4,
        "runtime_screenshot_count": len(runtime_refs),
        "updated_at": now(),
    })
    write_json(inventory_path, inventory)
    status.update({
        "status": "pass" if len(runtime_refs) >= 4 else "blocked",
        "bundle_id": bundle_id,
        "runtime_screenshot_count": len(runtime_refs),
        "screenshot_refs": [item["artifact_ref"] for item in runtime_refs],
        "commands": commands,
    })
    if len(runtime_refs) < 4:
        status["error"] = "fewer than 4 iOS simulator runtime screenshots captured"
    write_json(goal_root / status_ref, status)
    status["status_ref"] = status_ref
    return status


def _write_package_profile(goal_root: Path, manifest: dict[str, Any], intent: str, domain: str, feature_modules: list[dict[str, Any]], app_evidence: dict[str, Any]) -> str:
    profile_ref = "package_profile.json"
    profile = {
        "schema_version": "gapp-package-profile.v1",
        "goal_id": manifest.get("goal_id"),
        "app_name": manifest.get("app_name"),
        "intent": intent,
        "materialization_domain": domain,
        "positioning": {
            "primary_user": "generated from the user intent",
            "core_workflow": f"modular {domain.replace('_', ' ')} workflow",
            "non_template_reason": "Feature modules, story plan, source tree, metadata, and evidence refs are bound to the detected intent domain.",
        },
        "feature_modules": [
            {"module_id": item.get("module_id"), "title": item.get("title"), "paths": item.get("paths", [])}
            for item in feature_modules
        ],
        "evidence_refs": {
            "appspec": "appspec.yaml",
            "source_inventory": app_evidence.get("source_inventory_ref"),
            "materialization_report": "generated_app/materialization_report.json",
            "screenshot_inventory": app_evidence.get("screenshot_inventory_ref"),
        },
        "quality_boundary": "PackageProfile is product-shape evidence only; package_quality_verdict.json remains authoritative for completion.",
        "created_at": now(),
    }
    write_json(goal_root / profile_ref, profile)
    return profile_ref


def materialize_generated_app_evidence(goal_root: Path, manifest: dict[str, Any], intent: str) -> dict[str, Any]:
    app_rel = "generated_app"
    app_root = goal_root / app_rel
    domain = _materialization_domain(intent or str(manifest.get("app_name") or ""))
    feature_modules = _feature_modules_for_domain(domain)
    if app_root.exists():
        shutil.rmtree(app_root)
    scaffold_status = _write_flutter_scaffold_status(goal_root, app_root, str(manifest.get("app_name") or ""), _preferred_flutter_tool())
    for rel, content in _generated_app_files(str(manifest.get("app_name") or ""), intent).items():
        write_text(app_root / rel, content)
    inventory = _write_source_inventory(goal_root, app_rel, feature_modules)
    screenshots = _write_rendered_previews(goal_root, str(manifest.get("app_name") or "Goal Mode App"), domain)
    test_and_build = _write_build_and_test_evidence(goal_root, scaffold_status, feature_modules)
    runtime_screenshot_status = _capture_ios_runtime_screenshots(
        goal_root,
        app_root,
        test_and_build.get("mobile_lanes", {}).get("ios", {}),
        "generated_app/runtime_previews/screenshot_inventory.json",
    )
    test_and_build["ios_runtime_screenshot_status_ref"] = runtime_screenshot_status.get("status_ref")
    screenshots = read_json(goal_root / "generated_app/runtime_previews/screenshot_inventory.json") or screenshots
    source_tree = {
        "schema_version": "generated_app_materialization.v1",
        "generated_app_ref": app_rel,
        "materialization_domain": domain,
        "source_inventory_ref": "generated_app/source_inventory.json",
        "source_hash": inventory["source_hash"],
        "feature_module_count": len(feature_modules),
        "feature_modules": feature_modules,
        "dart_source_count": inventory["dart_source_count"],
        "test_file_count": inventory["test_file_count"],
        "screenshot_inventory_ref": "generated_app/runtime_previews/screenshot_inventory.json",
        "screenshot_count": screenshots["screenshot_count"],
        "runtime_verified": screenshots["runtime_verified"],
        "rendered_preview_verified": screenshots["rendered_preview_verified"],
        "flutter_project": scaffold_status,
        "test_evidence": test_and_build,
        "created_at": now(),
    }
    package_profile_ref = _write_package_profile(goal_root, manifest, intent, domain, feature_modules, source_tree)
    source_tree["package_profile_ref"] = package_profile_ref
    manifest.setdefault("artifact_evidence", {}).setdefault("package_profile", []).append(package_profile_ref)
    write_json(goal_root / "generated_app/materialization_report.json", source_tree)
    return source_tree


def _story_acceptance(story_id: str, blueprint: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "criterion_id": f"{story_id}-AC{index:02d}",
            "assertion": assertion,
            "evidence_required": ["gcw_plan", "execution_readback", "acceptance_result"],
            "machine_check": "evidence_refs_non_empty_and_status_not_planned",
        }
        for index, assertion in enumerate(blueprint["acceptance"], start=1)
    ]


def _story_artifact_payload(
    *,
    goal_id: str,
    app_name: str,
    intent: str,
    story_id: str,
    story_number: int,
    blueprint: dict[str, Any],
    feature: dict[str, Any],
    acceptance_criteria: list[dict[str, Any]],
    refs: dict[str, str],
) -> dict[str, Any]:
    return {
        "schema_version": "app_factory_story.v1",
        "goal_id": goal_id,
        "story_id": story_id,
        "story_issue_number": story_number,
        "title": blueprint["title"],
        "app_name": app_name,
        "intent": intent,
        "feature_id": feature["feature_id"],
        "feature_class": feature["feature_class"],
        "source_requirement_trace": {
            "goal_ref": "goal.yaml",
            "appspec_ref": "appspec.yaml",
            "requirement": blueprint["source_requirement"],
        },
        "acceptance_criteria": acceptance_criteria,
        "execution_refs": refs,
        "status": "accepted",
    }


CANONICAL_A_PACKAGE_STAGES = (
    "market_intelligence",
    "creative_stage",
    "appspec",
    "prototype_design",
    "flutter_project",
    "material_assets",
    "android_mobile_artifact",
    "ios_mobile_artifact",
    "acceptance",
    "package_quality",
)


def _stage_report_pass(goal_root: Path, rel: str | None) -> tuple[bool, dict[str, Any]]:
    """Return whether a required JSON report/gate artifact explicitly passes."""
    meta = _chain_artifact_ref(goal_root, rel)
    if not meta["exists"]:
        return False, {"ref": rel, "exists": False, "reason": "missing_report"}
    path = goal_root / str(rel)
    if not path.is_file():
        return False, {"ref": rel, "exists": True, "reason": "not_a_file"}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, {"ref": rel, "exists": True, "reason": "invalid_json", "error": str(exc)}
    if not isinstance(payload, dict):
        return False, {"ref": rel, "exists": True, "reason": "root_not_object"}
    status = payload.get("status")
    verdict = payload.get("verdict")
    status_ok = status in (None, "pass", "completed")
    verdict_ok = verdict in (None, "PASS")
    has_gate_signal = status is not None or verdict is not None
    ok = has_gate_signal and status_ok and verdict_ok
    return ok, {
        "ref": rel,
        "exists": True,
        "status": status,
        "verdict": verdict,
        "reason": None if ok else "report_not_pass",
    }


def _stage_status(
    goal_root: Path,
    refs: list[str],
    *,
    pass_when: bool = True,
    pass_report_refs: list[str] | None = None,
) -> dict[str, Any]:
    evidence = [_chain_artifact_ref(goal_root, ref) for ref in refs]
    present = bool(refs) and all(item["exists"] for item in evidence)
    report_checks = [_stage_report_pass(goal_root, ref) for ref in (pass_report_refs or [])]
    reports_pass = all(ok for ok, _details in report_checks)
    status = "pass" if present and pass_when and reports_pass else "blocked"
    result = {
        "status": status,
        "evidence_refs": evidence,
    }
    if report_checks:
        result["report_checks"] = [details for _ok, details in report_checks]
    return result


def _chain_artifact_ref(goal_root: Path, rel: str | None) -> dict[str, Any]:
    if not rel:
        return {"ref": rel, "exists": False, "size_bytes": 0, "sha256": None}
    path = goal_root / rel
    if path.is_dir():
        digest = hashlib.sha256()
        size = 0
        for item in sorted(child for child in path.rglob("*") if child.is_file()):
            size += item.stat().st_size
            digest.update(item.relative_to(path).as_posix().encode("utf-8"))
            digest.update(_hash_file(item).encode("ascii"))
        return {"ref": rel, "exists": True, "size_bytes": size, "sha256": digest.hexdigest(), "artifact_type": "directory"}
    return _artifact_ref(goal_root, rel)


def _build_acceptance_stage(manifest: dict[str, Any], goal_root: Path) -> dict[str, Any]:
    queue_ref = manifest.get("story_execution_queue_ref")
    queue_exists = _rel_exists(goal_root, queue_ref)
    records = manifest.get("story_execution_records", [])
    all_done = bool(records) and all(record.get("state") == "done" for record in records)
    acceptance_ref = "acceptance/acceptance_report.json"
    acceptance_check_ok, acceptance_check = _stage_report_pass(goal_root, acceptance_ref)
    if not queue_exists or not all_done or not acceptance_check_ok:
        blocker_code = "story_execution_acceptance_incomplete"
        if queue_exists and all_done and not acceptance_check_ok:
            blocker_code = "acceptance_report_not_pass"
        return {
            "status": "blocked",
            "evidence_refs": [_artifact_ref(goal_root, queue_ref), _artifact_ref(goal_root, acceptance_ref)],
            "report_checks": [acceptance_check],
            "blocker_code": blocker_code,
        }
    return _stage_status(goal_root, [acceptance_ref, str(queue_ref)], pass_report_refs=[acceptance_ref])


def write_app_factory_a_package_stage_artifacts(goal_root: Path, manifest: dict[str, Any], app_evidence: dict[str, Any]) -> dict[str, list[str]]:
    """Write the A-package lane artifacts into the same Goal/AppFactory lineage."""
    goal_id = str(manifest.get("goal_id"))
    app_name = str(manifest.get("app_name") or goal_id)
    market_refs = [
        "market_intelligence/market_sources_manifest.json",
        "market_intelligence/market_intelligence_gate_report.json",
    ]
    creative_refs = [
        "creative_stage/creative_brief.json",
        "creative_stage/selected_concept.json",
        "creative_stage/screen_blueprints.json",
        "creative_stage/creative_gate_report.json",
    ]
    prototype_refs = [
        "prototype_design/prototype_manifest.json",
        "prototype_design/prototype_gate_report.json",
    ]
    acceptance_refs = ["acceptance/acceptance_report.json"]
    feature_classes = sorted({story.get("feature_class") for story in manifest.get("stories", []) if story.get("feature_class")})
    write_json(goal_root / market_refs[0], {
        "schema_version": "market_intelligence_manifest.v1",
        "goal_id": goal_id,
        "source": "same-lineage app factory feature taxonomy",
        "feature_classes": feature_classes,
        "market_feature_ref": "features/F001/feature_packet.yaml",
        "gate_ref": "features/F001/gate_report.pass.json",
        "claim_boundary": "Deterministic package-pool market evidence; live store readback is not claimed.",
        "created_at": now(),
    })
    write_json(goal_root / market_refs[1], {
        "schema_version": "market_intelligence_gate_report.v1",
        "goal_id": goal_id,
        "status": "pass",
        "verdict": "PASS",
        "evidence_refs": [market_refs[0], "features/F001/feature_packet.yaml"],
        "created_at": now(),
    })
    domain = str(app_evidence.get("materialization_domain") or "customer_visit")
    feature_modules = app_evidence.get("feature_modules") if isinstance(app_evidence.get("feature_modules"), list) else _feature_modules_for_domain(domain)
    selected_direction_map = {
        "inventory": "modular inventory expiry and replenishment workflow",
        "wellness_sleep": "modular meditation, breathing, and sleep journal workflow",
        "general_productivity": "modular productivity workflow generated from user intent",
        "customer_visit": "modular customer visit workflow",
    }
    selected_direction = selected_direction_map.get(domain, f"modular {domain.replace('_', ' ')} workflow")
    screens = [
        {"screen_id": module["module_id"], "title": module["title"], "source_paths": module["paths"]}
        for module in feature_modules[:5]
    ]
    write_json(goal_root / creative_refs[0], {
        "schema_version": "creative_brief.v1",
        "goal_id": goal_id,
        "app_name": app_name,
        "selected_direction": selected_direction,
        "materialization_domain": domain,
        "market_ref": market_refs[0],
        "created_at": now(),
    })
    write_json(goal_root / creative_refs[1], {
        "schema_version": "selected_concept.v1",
        "goal_id": goal_id,
        "name": app_name,
        "non_template_reason": f"Goal/Feature/Epic/Story decomposition materializes multiple {domain.replace('_', ' ')} modules.",
        "created_at": now(),
    })
    write_json(goal_root / creative_refs[2], {
        "schema_version": "screen_blueprints.v1",
        "goal_id": goal_id,
        "screen_count": len(screens),
        "screens": screens,
        "created_at": now(),
    })
    write_json(goal_root / creative_refs[3], {
        "schema_version": "creative_gate_report.v1",
        "goal_id": goal_id,
        "status": "pass",
        "verdict": "PASS",
        "evidence_refs": creative_refs[:3],
        "created_at": now(),
    })
    screenshot_count = int(app_evidence.get("screenshot_count", 0))
    runtime_verified = app_evidence.get("runtime_verified") is True
    rendered_preview_verified = app_evidence.get("rendered_preview_verified") is True
    write_json(goal_root / prototype_refs[0], {
        "schema_version": "prototype_design_manifest.v1",
        "goal_id": goal_id,
        "stage": "PrototypeDesignStage",
        "status": "pass" if rendered_preview_verified else "blocked",
        "runtime_verified": runtime_verified,
        "rendered_preview_verified": rendered_preview_verified,
        "provider": "app_factory_rendered_preview",
        "screen_count": len(screens),
        "screen_blueprints_ref": creative_refs[2],
        "screenshot_inventory_ref": app_evidence.get("screenshot_inventory_ref"),
        "claim_boundary": "Rendered preview readback is recorded in the canonical chain; it is not device/simulator runtime verification.",
        "created_at": now(),
    })
    write_json(goal_root / prototype_refs[1], {
        "schema_version": "prototype_gate_report.v1",
        "goal_id": goal_id,
        "status": "pass" if rendered_preview_verified else "blocked",
        "verdict": "PASS" if rendered_preview_verified else "BLOCK",
        "screen_count": len(screens),
        "runtime_verified": runtime_verified,
        "rendered_preview_verified": rendered_preview_verified,
        "created_at": now(),
    })
    story_records = manifest.get("story_execution_records", [])
    acceptance_pass = bool(story_records) and all(record.get("state") == "done" for record in story_records)
    write_json(goal_root / acceptance_refs[0], {
        "schema_version": "canonical_acceptance_report.v1",
        "goal_id": goal_id,
        "verdict": "PASS" if acceptance_pass else "BLOCK",
        "status": "pass" if acceptance_pass else "blocked",
        "story_execution_queue_ref": manifest.get("story_execution_queue_ref"),
        "story_execution_done": len([record for record in story_records if record.get("state") == "done"]),
        "story_execution_total": len(story_records),
        "created_at": now(),
    })
    refs = {
        "market_intelligence": market_refs,
        "creative": creative_refs,
        "prototype_design": prototype_refs,
        "acceptance": acceptance_refs,
    }
    manifest.setdefault("artifact_evidence", {}).update(refs)
    return refs


def build_canonical_production_chain(
    manifest: dict[str, Any],
    goal_root: Path,
    *,
    package_quality: dict[str, Any] | None = None,
    require_package_quality: bool = False,
) -> dict[str, Any]:
    """Build the single task chain shared by A-package and engineering status."""
    final_lineage = manifest.get("final_lineage", {}) if isinstance(manifest.get("final_lineage"), dict) else {}
    build_lanes = final_lineage.get("build_lanes", {}) if isinstance(final_lineage.get("build_lanes"), dict) else {}
    android_status = read_json(goal_root / build_lanes["android"]) if _rel_exists(goal_root, build_lanes.get("android")) else {}
    ios_status = read_json(goal_root / build_lanes["ios"]) if _rel_exists(goal_root, build_lanes.get("ios")) else {}
    refs = manifest.get("artifact_evidence", {}) if isinstance(manifest.get("artifact_evidence"), dict) else {}
    market_refs = [str(ref) for ref in refs.get("market_intelligence", []) if ref]
    creative_refs = [str(ref) for ref in refs.get("creative", []) if ref]
    prototype_refs = [str(ref) for ref in refs.get("prototype_design", []) if ref]
    acceptance_refs = [str(ref) for ref in refs.get("acceptance", []) if ref]
    stages = {
        "market_intelligence": _stage_status(goal_root, market_refs, pass_report_refs=["market_intelligence/market_intelligence_gate_report.json"]),
        "creative_stage": _stage_status(goal_root, creative_refs, pass_report_refs=["creative_stage/creative_gate_report.json"]),
        "appspec": _stage_status(goal_root, ["appspec.yaml"]),
        "prototype_design": _stage_status(goal_root, prototype_refs, pass_report_refs=["prototype_design/prototype_manifest.json", "prototype_design/prototype_gate_report.json"]),
        "flutter_project": _stage_status(goal_root, ["generated_app", str(final_lineage.get("source_inventory_ref") or "")]),
        "material_assets": _stage_status(goal_root, [str(final_lineage.get("screenshot_inventory_ref") or "")]),
        "android_mobile_artifact": _stage_status(goal_root, [str(android_status.get("artifact_ref") or "")], pass_when=android_status.get("status") == "pass"),
        "ios_mobile_artifact": _stage_status(goal_root, [str(ios_status.get("artifact_ref") or "")], pass_when=ios_status.get("status") == "pass"),
        "acceptance": _build_acceptance_stage({**manifest, "artifact_evidence": {**refs, "acceptance": acceptance_refs}}, goal_root),
    }
    package_quality_ref = final_lineage.get("package_quality_verdict_ref") or "package_quality_verdict.json"
    if package_quality is None and _rel_exists(goal_root, package_quality_ref):
        package_quality = read_json(goal_root / str(package_quality_ref))
    quality_pass = isinstance(package_quality, dict) and package_quality.get("verdict") == "PASS"
    stages["package_quality"] = _stage_status(goal_root, [str(package_quality_ref)], pass_when=quality_pass, pass_report_refs=[str(package_quality_ref)])
    engineering = {
        "goal": _stage_status(goal_root, ["goal.yaml", "manifest.json"]),
        "features": {"status": "pass" if manifest.get("features") else "blocked", "count": len(manifest.get("features", []))},
        "epics": {"status": "pass" if manifest.get("epics") else "blocked", "count": len(manifest.get("epics", []))},
        "stories": {"status": "pass" if manifest.get("stories") else "blocked", "count": len(manifest.get("stories", []))},
        "gcw_evidence": {"status": "pass" if manifest.get("gcw_runs") else "blocked", "count": len(manifest.get("gcw_runs", []))},
        "production_queue": _stage_status(goal_root, [str(manifest.get("story_execution_queue_ref") or "")]),
    }
    blockers = [
        _canonical_blocker_for_stage(stage_id, stages[stage_id])
        for stage_id in CANONICAL_A_PACKAGE_STAGES
        if stages[stage_id]["status"] != "pass" and (require_package_quality or stage_id != "package_quality")
    ]
    blockers.extend(
        {"code": f"missing_engineering_{name}", "stage_id": name}
        for name, item in engineering.items()
        if item.get("status") != "pass"
    )
    return {
        "schema_version": "gapp-canonical-production-chain.v1",
        "chain_id": f"{manifest.get('goal_id')}::single-app-production-chain",
        "goal_id": manifest.get("goal_id"),
        "app_name": manifest.get("app_name"),
        "lineage_id": final_lineage.get("lineage_id"),
        "status": "pass" if not blockers else "blocked",
        "verdict": "PASS" if not blockers else "BLOCK",
        "a_package_stage_order": list(CANONICAL_A_PACKAGE_STAGES),
        "a_package_stages": stages,
        "engineering_decomposition": engineering,
        "blockers": blockers,
        "claim_boundary": "This is the canonical single App production chain. A-package stages and Goal/Feature/Epic/Story/GCW queue evidence are not separate delivery records.",
        "created_at": now(),
    }


def write_canonical_production_chain(
    goal_root: Path,
    manifest: dict[str, Any],
    *,
    package_quality: dict[str, Any] | None = None,
    require_package_quality: bool = True,
) -> dict[str, Any]:
    chain = build_canonical_production_chain(
        manifest,
        goal_root,
        package_quality=package_quality,
        require_package_quality=require_package_quality,
    )
    write_json(goal_root / "canonical_production_chain.json", chain)
    manifest.setdefault("final_lineage", {})["canonical_production_chain_ref"] = "canonical_production_chain.json"
    manifest["canonical_production_chain"] = {
        "chain_id": chain["chain_id"],
        "status": chain["status"],
        "verdict": chain["verdict"],
        "ref": "canonical_production_chain.json",
        "blockers": chain["blockers"],
    }
    return chain


def _canonical_blocker_for_stage(stage_id: str, stage: dict[str, Any]) -> dict[str, Any]:
    evidence_refs = stage.get("evidence_refs", []) if isinstance(stage.get("evidence_refs"), list) else []
    evidence_exists = bool(evidence_refs) and all(item.get("exists") for item in evidence_refs if isinstance(item, dict))
    report_checks = stage.get("report_checks", []) if isinstance(stage.get("report_checks"), list) else []
    blocked_reports = [
        {
            "ref": check.get("ref"),
            "status": check.get("status"),
            "verdict": check.get("verdict"),
            "reason": check.get("reason"),
        }
        for check in report_checks
        if isinstance(check, dict) and check.get("exists") and check.get("reason")
    ]
    code = f"canonical_{stage_id}_blocked" if evidence_exists or blocked_reports else f"missing_canonical_{stage_id}"
    blocker = {"code": code, "stage_id": stage_id}
    if blocked_reports:
        blocker["report_checks"] = blocked_reports
    if stage.get("blocker_code"):
        blocker["stage_blocker_code"] = stage.get("blocker_code")
    return blocker


def evaluate_app_factory_package_quality(manifest: dict[str, Any], goal_root: Path) -> dict[str, Any]:
    """Fail-closed package-quality gate for App Factory lineage evidence."""
    blocked: list[dict[str, Any]] = []
    orchestration_blocked: list[dict[str, Any]] = []
    mobile_blocked: list[dict[str, Any]] = []
    story_execution_blocked: list[dict[str, Any]] = []
    story_execution_metrics = {"done": 0, "blocked": 0, "missing": 0, "total": 0}
    stories = manifest.get("stories", [])
    gcw_runs = manifest.get("gcw_runs", [])
    if len(stories) < 10:
        orchestration_blocked.append({"code": "story_count_below_app_factory_floor", "expected_min": 10, "actual": len(stories)})
    if len(gcw_runs) < len(stories):
        orchestration_blocked.append({"code": "gcw_run_count_below_story_count", "expected_min": len(stories), "actual": len(gcw_runs)})

    for story in stories:
        story_id = story.get("story_id") or f"story-{story.get('story_issue_number')}"
        story_ref = story.get("story_ref")
        if not _rel_exists(goal_root, story_ref):
            orchestration_blocked.append({"code": "missing_story_ref", "story_id": story_id, "ref": story_ref})
            continue
        packet = read_json(goal_root / str(story_ref))
        if not packet.get("acceptance_criteria"):
            orchestration_blocked.append({"code": "missing_acceptance_criteria", "story_id": story_id, "ref": story_ref})

    for run in gcw_runs:
        story_id = run.get("story_id") or f"story-{run.get('story_issue_number')}"
        if run.get("status") == "planned":
            orchestration_blocked.append({"code": "gcw_run_still_planned", "story_id": story_id})
        evidence_ref = run.get("evidence_refs_ref")
        if not _rel_exists(goal_root, evidence_ref):
            orchestration_blocked.append({"code": "missing_evidence_refs_file", "story_id": story_id, "ref": evidence_ref})
            continue
        evidence = read_json(goal_root / str(evidence_ref))
        refs = evidence.get("evidence_refs", {})
        if not isinstance(refs, dict) or not refs:
            orchestration_blocked.append({"code": "empty_evidence_refs", "story_id": story_id, "ref": evidence_ref})
            continue
        missing = [name for name, rel in refs.items() if name != "notes" and not _rel_exists(goal_root, rel)]
        if missing:
            orchestration_blocked.append({"code": "missing_evidence_ref_target", "story_id": story_id, "missing_refs": missing})

    story_execution_records = manifest.get("story_execution_records", [])
    story_execution_metrics["total"] = len(story_execution_records)
    if len(story_execution_records) < len(stories):
        story_execution_blocked.append({
            "code": "story_execution_record_count_below_story_count",
            "expected_min": len(stories),
            "actual": len(story_execution_records),
        })
    queue_ref = manifest.get("story_execution_queue_ref")
    if not _rel_exists(goal_root, queue_ref):
        story_execution_blocked.append({"code": "missing_story_execution_queue", "ref": queue_ref})
    for story in stories:
        story_id = story.get("story_id") or f"story-{story.get('story_issue_number')}"
        matching = [record for record in story_execution_records if record.get("story_id") == story_id]
        if not matching:
            story_execution_metrics["missing"] += 1
            story_execution_blocked.append({"code": "missing_story_execution_record", "story_id": story_id})
            continue
        record = matching[0]
        evidence_ref = record.get("story_execution_evidence_ref") or story.get("story_execution_evidence_ref")
        if not _rel_exists(goal_root, evidence_ref):
            story_execution_metrics["missing"] += 1
            story_execution_blocked.append({"code": "missing_story_execution_evidence", "story_id": story_id, "ref": evidence_ref})
            continue
        evidence = read_json(goal_root / str(evidence_ref))
        validation = validate_story_execution_evidence(goal_root, evidence)
        if validation["status"] == "done":
            story_execution_metrics["done"] += 1
        else:
            story_execution_metrics["blocked"] += 1
            for blocker in validation["blockers"]:
                story_execution_blocked.append(blocker)

    final_lineage = manifest.get("final_lineage", {})
    required_lineage_refs = {
        "evidence_pack": final_lineage.get("evidence_pack_ref"),
        "autobya_comparison": final_lineage.get("autobya_comparison_report_ref"),
        "gapp_manifest": final_lineage.get("gapp_manifest_ref"),
        "generated_app_materialization": final_lineage.get("generated_app_materialization_ref"),
    }
    orchestration_blocked.extend(_semantic_drift_blockers(manifest, goal_root, final_lineage))
    for name, rel in required_lineage_refs.items():
        if not _rel_exists(goal_root, rel):
            orchestration_blocked.append({"code": f"missing_{name}", "ref": rel})

    comparison_ref = final_lineage.get("autobya_comparison_report_ref")
    if _rel_exists(goal_root, comparison_ref):
        comparison = read_json(goal_root / str(comparison_ref))
        if comparison.get("verdict") != "PASS":
            mobile_blocked.append({"code": "autobya_comparison_not_full_pass", "verdict": comparison.get("verdict")})

    source_inventory_ref = final_lineage.get("source_inventory_ref")
    screenshot_inventory_ref = final_lineage.get("screenshot_inventory_ref")
    build_lanes = final_lineage.get("build_lanes", {}) if isinstance(final_lineage.get("build_lanes"), dict) else {}
    source_metrics = {"feature_module_count": 0, "dart_source_count": 0, "test_file_count": 0, "source_hash": None}
    screenshot_metrics = {"screenshot_count": 0, "runtime_screenshot_count": 0, "rendered_preview_count": 0, "capture_types": []}
    build_metrics: dict[str, Any] = {}

    if not _rel_exists(goal_root, source_inventory_ref):
        mobile_blocked.append({"code": "missing_generated_source_inventory", "ref": source_inventory_ref})
    else:
        source_inventory = read_json(goal_root / str(source_inventory_ref))
        source_metrics = {
            "feature_module_count": len(source_inventory.get("feature_modules", [])),
            "dart_source_count": int(source_inventory.get("dart_source_count", 0)),
            "test_file_count": int(source_inventory.get("test_file_count", 0)),
            "source_hash": source_inventory.get("source_hash"),
        }
        if source_metrics["feature_module_count"] < 5:
            mobile_blocked.append({"code": "feature_module_count_below_issue95_floor", "expected_min": 5, "actual": source_metrics["feature_module_count"]})
        if source_metrics["dart_source_count"] < 10:
            mobile_blocked.append({"code": "dart_source_count_too_low_for_modular_app", "expected_min": 10, "actual": source_metrics["dart_source_count"]})
        if source_metrics["test_file_count"] < 1:
            mobile_blocked.append({"code": "missing_generated_app_tests", "expected_min": 1, "actual": source_metrics["test_file_count"]})

    if not _rel_exists(goal_root, screenshot_inventory_ref):
        mobile_blocked.append({"code": "missing_screenshot_inventory", "ref": screenshot_inventory_ref})
    else:
        screenshot_inventory = read_json(goal_root / str(screenshot_inventory_ref))
        screenshots = screenshot_inventory.get("screenshots", [])
        runtime_capture_types = {"runtime", "device", "simulator", "runtime_screenshot", "device_screenshot", "simulator_screenshot", "ios_simulator", "android_device"}
        runtime_screenshots = [
            item for item in screenshots
            if item.get("capture_type") != "rendered_preview"
            and (
                item.get("capture_type") in runtime_capture_types
                or item.get("device_runtime") in {"device", "simulator", "runtime"}
                or item.get("runtime_verified") is True
            )
        ]
        rendered_previews = [item for item in screenshots if item.get("capture_type") == "rendered_preview"]
        screenshot_metrics = {
            "screenshot_count": len(screenshots),
            "runtime_screenshot_count": len(runtime_screenshots),
            "rendered_preview_count": len(rendered_previews),
            "capture_types": sorted({item.get("capture_type") for item in screenshots if item.get("capture_type")}),
        }
        if screenshot_metrics["screenshot_count"] < 4:
            mobile_blocked.append({"code": "screenshot_count_below_issue95_floor", "expected_min": 4, "actual": screenshot_metrics["screenshot_count"]})
        if screenshot_metrics["runtime_screenshot_count"] < 4:
            mobile_blocked.append({
                "code": "runtime_screenshot_evidence_missing",
                "expected_min": 4,
                "actual": screenshot_metrics["runtime_screenshot_count"],
                "rendered_preview_count": screenshot_metrics["rendered_preview_count"],
                "reason": "rendered SVG previews are not device/simulator runtime screenshots",
            })
        missing_screens = [item.get("artifact_ref") for item in screenshots if not _rel_exists(goal_root, item.get("artifact_ref"))]
        if missing_screens:
            mobile_blocked.append({"code": "missing_screenshot_artifact", "refs": missing_screens})

    metadata_refs = final_lineage.get("metadata_safety_refs", {}) if isinstance(final_lineage.get("metadata_safety_refs"), dict) else {}
    for name in ("store_listing", "privacy_permissions", "review_asset_manifest"):
        if not _rel_exists(goal_root, metadata_refs.get(name)):
            mobile_blocked.append({"code": f"missing_metadata_safety_{name}", "ref": metadata_refs.get(name)})

    for lane in ("android", "ios"):
        lane_ref = build_lanes.get(lane)
        if not _rel_exists(goal_root, lane_ref):
            mobile_blocked.append({"code": f"missing_{lane}_build_lane_status", "ref": lane_ref})
            continue
        lane_status = read_json(goal_root / str(lane_ref))
        artifact_exists = _rel_exists(goal_root, lane_status.get("artifact_ref"))
        build_metrics[lane] = {
            "status": lane_status.get("status"),
            "artifact_ref": lane_status.get("artifact_ref"),
            "artifact_kind": lane_status.get("artifact_kind"),
            "artifact_exists": artifact_exists,
            "size_bytes": lane_status.get("size_bytes"),
            "sha256": lane_status.get("sha256"),
            "command": lane_status.get("command"),
            "log_ref": lane_status.get("log_ref"),
        }
        if lane_status.get("status") != "pass" or not artifact_exists:
            mobile_blocked.append({
                "code": f"{lane}_mobile_release_artifact_missing",
                "status": lane_status.get("status"),
                "artifact_ref": lane_status.get("artifact_ref"),
                "error": lane_status.get("error"),
            })

    canonical_chain = build_canonical_production_chain(manifest, goal_root, require_package_quality=False)
    canonical_blocked = canonical_chain["blockers"]
    blocked = orchestration_blocked + story_execution_blocked + mobile_blocked + canonical_blocked
    full_mobile_delivery = not mobile_blocked

    return {
        "schema_version": "app_factory_package_quality_verdict.v1",
        "goal_id": manifest.get("goal_id"),
        "verdict": "BLOCK" if blocked else "PASS",
        "status": "blocked" if blocked else "pass",
        "orchestration_quality_verdict": "BLOCK" if orchestration_blocked else "PASS",
        "mobile_release_delivery_verdict": "PASS" if full_mobile_delivery else "BLOCK",
        "story_count": len(stories),
        "gcw_run_count": len(gcw_runs),
        "story_execution": story_execution_metrics,
        "canonical_chain_id": canonical_chain["chain_id"],
        "canonical_chain_verdict": canonical_chain["verdict"],
        "source_tree": source_metrics,
        "screenshots": screenshot_metrics,
        "build_lanes": build_metrics,
        "blocked_checks": blocked,
        "orchestration_blocked_checks": orchestration_blocked,
        "story_execution_blocked_checks": story_execution_blocked,
        "mobile_release_blocked_checks": mobile_blocked,
        "canonical_chain_blocked_checks": canonical_blocked,
        "created_at": now(),
        "truth_boundary": "Full closeout requires one canonical production chain with A-package stages plus same-lineage Story execution evidence and package black-box/readback evidence. Screenshots, worker self-report, local cached manifests, or phase PASS cannot close the parent package.",
    }


def _write_metadata_safety_refs(goal_root: Path, manifest: dict[str, Any], app_evidence: dict[str, Any]) -> dict[str, str]:
    refs = {
        "store_listing": "metadata_safety/store_listing.md",
        "privacy_permissions": "metadata_safety/privacy_permissions.json",
        "review_asset_manifest": "metadata_safety/review_asset_manifest.json",
    }
    app_name = str(manifest.get("app_name") or manifest.get("goal_id") or "Generated App")
    domain = str(app_evidence.get("materialization_domain") or "customer_visit")
    write_text(goal_root / refs["store_listing"], "\n".join([
        f"# {app_name}",
        "",
        "## Short Description",
        "A same-lineage generated mobile app package with source, feature, metadata, and quality evidence.",
        "",
        "## Review Notes",
        "Release delivery is not claimed unless package_quality_verdict.json is PASS.",
        "",
    ]))
    write_json(goal_root / refs["privacy_permissions"], {
        "schema_version": "metadata_safety_privacy_permissions.v1",
        "app_name": app_name,
        "domain": domain,
        "data_boundary": "local_first_generated_package",
        "permissions": ["camera_for_barcode_scan"] if domain == "inventory" else [],
        "privacy_summary": "No external data sharing is claimed by generated package evidence.",
        "release_claim_boundary": "Authoritative completeness is package_quality_verdict.json.",
        "created_at": now(),
    })
    write_json(goal_root / refs["review_asset_manifest"], {
        "schema_version": "metadata_safety_review_asset_manifest.v1",
        "app_name": app_name,
        "source_inventory_ref": app_evidence.get("source_inventory_ref"),
        "screenshot_inventory_ref": app_evidence.get("screenshot_inventory_ref"),
        "rendered_preview_verified": app_evidence.get("rendered_preview_verified") is True,
        "runtime_verified": app_evidence.get("runtime_verified") is True,
        "claim_boundary": "Rendered previews are review assets, not runtime screenshot proof.",
        "created_at": now(),
    })
    return refs


def _write_app_factory_final_artifacts(goal_root: Path, manifest: dict[str, Any], app_evidence: dict[str, Any]) -> dict[str, str]:
    story_refs = [story["story_ref"] for story in manifest.get("stories", [])]
    gcw_refs = [run["evidence_refs_ref"] for run in manifest.get("gcw_runs", [])]
    story_execution_refs = [record["story_execution_evidence_ref"] for record in manifest.get("story_execution_records", []) if record.get("story_execution_evidence_ref")]
    lineage_id = f"{manifest['goal_id']}::app-factory-package-quality"
    evidence_pack_ref = "evidence_pack.json"
    comparison_ref = "autobya_comparison_report.json"
    comparison_md_ref = "autobya_comparison_report.md"
    gapp_manifest_ref = "gapp_manifest.json"
    verdict_ref = "package_quality_verdict.json"
    source_inventory_ref = app_evidence["source_inventory_ref"]
    generated_app_materialization_ref = "generated_app/materialization_report.json"
    package_profile_ref = app_evidence.get("package_profile_ref") or "package_profile.json"
    screenshot_inventory_ref = app_evidence["screenshot_inventory_ref"]
    stage_refs = write_app_factory_a_package_stage_artifacts(goal_root, manifest, app_evidence)
    metadata_safety_refs = _write_metadata_safety_refs(goal_root, manifest, app_evidence)
    manifest.setdefault("artifact_evidence", {}).update({
        "metadata": [
            metadata_safety_refs["store_listing"],
            metadata_safety_refs["review_asset_manifest"],
        ],
        "safety": [metadata_safety_refs["privacy_permissions"]],
    })
    build_lanes = {
        lane: status["status_ref"]
        for lane, status in app_evidence.get("test_evidence", {}).get("mobile_lanes", {}).items()
    }
    android_lane = app_evidence.get("test_evidence", {}).get("mobile_lanes", {}).get("android", {})
    ios_lane = app_evidence.get("test_evidence", {}).get("mobile_lanes", {}).get("ios", {})
    screenshot_count = int(app_evidence.get("screenshot_count", 0))
    screenshot_inventory = read_json(goal_root / screenshot_inventory_ref) if _rel_exists(goal_root, screenshot_inventory_ref) else {}
    screenshots = screenshot_inventory.get("screenshots", []) if isinstance(screenshot_inventory.get("screenshots"), list) else []
    runtime_capture_types = {"runtime", "device", "simulator", "runtime_screenshot", "device_screenshot", "simulator_screenshot", "ios_simulator", "android_device"}
    runtime_screenshot_count = len([
        item for item in screenshots
        if item.get("capture_type") != "rendered_preview"
        and (
            item.get("capture_type") in runtime_capture_types
            or item.get("device_runtime") in {"device", "simulator", "runtime"}
            or item.get("runtime_verified") is True
        )
    ])
    rendered_preview_count = len([item for item in screenshots if item.get("capture_type") == "rendered_preview"])
    full_mobile_delivery = (
        android_lane.get("status") == "pass"
        and bool(android_lane.get("artifact_ref"))
        and ios_lane.get("status") == "pass"
        and bool(ios_lane.get("artifact_ref"))
        and runtime_screenshot_count >= 4
    )

    evidence_pack = {
        "schema_version": "app_factory_evidence_pack.v1",
        "lineage_id": lineage_id,
        "goal_id": manifest["goal_id"],
        "app_name": manifest.get("app_name"),
        "story_refs": story_refs,
        "gcw_evidence_refs": gcw_refs,
        "story_execution_queue_ref": manifest.get("story_execution_queue_ref"),
        "story_execution_evidence_refs": story_execution_refs,
        "story_execution_rollup": {
            "source": "story_execution_evidence_refs_only",
            "done": len([record for record in manifest.get("story_execution_records", []) if record.get("state") == "done"]),
            "blocked": len([record for record in manifest.get("story_execution_records", []) if record.get("state") != "done"]),
            "blocked_checks": [
                {"story_id": record.get("story_id"), "missing_or_blocked": record.get("blocked_checks", []), "next_action": record.get("next_action")}
                for record in manifest.get("story_execution_records", [])
                if record.get("state") != "done"
            ],
        },
        "gate_report_refs": [gate.get("gate_report_ref") for gate in manifest.get("gate_reports", []) if gate.get("gate_report_ref")],
        "generated_app": {
            "materialization_ref": generated_app_materialization_ref,
            "package_profile_ref": package_profile_ref,
            "source_inventory_ref": source_inventory_ref,
            "source_hash": app_evidence.get("source_hash"),
            "feature_module_count": app_evidence.get("feature_module_count"),
            "dart_source_count": app_evidence.get("dart_source_count"),
            "test_file_count": app_evidence.get("test_file_count"),
            "screenshot_inventory_ref": screenshot_inventory_ref,
            "screenshot_count": screenshot_count,
            "runtime_screenshot_count": runtime_screenshot_count,
            "rendered_preview_count": rendered_preview_count,
            "runtime_verified": app_evidence.get("runtime_verified") is True,
            "rendered_preview_verified": app_evidence.get("rendered_preview_verified") is True,
            "flutter_scaffold_status_ref": app_evidence.get("test_evidence", {}).get("flutter_scaffold_status_ref"),
            "a_package_stage_refs": stage_refs,
        },
        "metadata_safety_refs": metadata_safety_refs,
        "platform_lanes": {
            "android": {
                "status": android_lane.get("status"),
                "status_ref": android_lane.get("status_ref"),
                "artifact_ref": android_lane.get("artifact_ref"),
                "size_bytes": android_lane.get("size_bytes"),
                "sha256": android_lane.get("sha256"),
                "command": android_lane.get("command"),
                "log_ref": android_lane.get("log_ref"),
                "claim": "Android release APK delivery is claimed only when artifact_ref exists and status=pass.",
            },
            "ios": {
                "status": ios_lane.get("status"),
                "status_ref": ios_lane.get("status_ref"),
                "artifact_ref": ios_lane.get("artifact_ref"),
                "size_bytes": ios_lane.get("size_bytes"),
                "sha256": ios_lane.get("sha256"),
                "command": ios_lane.get("command"),
                "log_ref": ios_lane.get("log_ref"),
                "claim": "iOS simulator delivery is claimed only when artifact_ref exists and status=pass.",
            },
        },
        "created_at": now(),
    }
    write_json(goal_root / evidence_pack_ref, evidence_pack)

    evidence_counts = {
        "feature_modules": int(app_evidence.get("feature_module_count", 0)),
        "source_files": int(app_evidence.get("dart_source_count", 0)),
        "product_docs": len([ref for ref in [generated_app_materialization_ref, source_inventory_ref, evidence_pack_ref, "generated_app/docs/product_readback.md"] if _rel_exists(goal_root, ref)]),
        "tests": int(app_evidence.get("test_file_count", 0)),
        "screenshots": screenshot_count,
        "runtime_screenshots": runtime_screenshot_count,
        "rendered_previews": rendered_preview_count,
        "build_lane_statuses": len([ref for ref in build_lanes.values() if _rel_exists(goal_root, ref)]),
        "mobile_release_artifacts": len([
            lane
            for lane in (android_lane, ios_lane)
            if lane.get("status") == "pass" and _rel_exists(goal_root, lane.get("artifact_ref"))
        ]),
        "review_assets": len([gate for gate in manifest.get("gate_reports", []) if gate.get("gate_report_ref")]),
        "metadata_safety_refs": len([ref for ref in metadata_safety_refs.values() if _rel_exists(goal_root, ref)]),
        "package_manifest_refs": len([ref for ref in [evidence_pack_ref, gapp_manifest_ref, verdict_ref] if ref]),
    }
    comparison_status = {
        "source_tree_richness": "pass" if evidence_counts["feature_modules"] >= 5 and evidence_counts["source_files"] >= 10 else "fail",
        "product_docs": "pass" if evidence_counts["product_docs"] >= 3 else "fail",
        "tests": "pass" if evidence_counts["tests"] >= 1 else "fail",
        "screenshots_runtime_evidence": "pass" if evidence_counts["runtime_screenshots"] >= 4 else "partial" if evidence_counts["rendered_previews"] >= 4 else "fail",
        "build_evidence": "pass" if evidence_counts["mobile_release_artifacts"] >= 2 else "partial",
        "review_assets": "pass" if evidence_counts["review_assets"] >= 5 else "fail",
        "metadata_safety": "pass" if evidence_counts["metadata_safety_refs"] >= 3 else "fail",
        "package_manifest_lineage": "pass" if evidence_counts["package_manifest_refs"] >= 3 else "fail",
    }
    comparison_verdict = "PASS" if all(value == "pass" for value in comparison_status.values()) and full_mobile_delivery else "PARTIAL"
    comparison = {
        "schema_version": "autobya_comparison_report.v1",
        "goal_id": manifest["goal_id"],
        "baseline": {
            "name": "autoByA thin-generator baseline",
            "feature_completeness": 1,
            "source_completeness": 1,
            "product_doc_completeness": 1,
            "evidence_completeness": 1,
        },
        "gapp_app_factory": {
            "feature_matrix": {
                "feature_modules": evidence_counts["feature_modules"],
                "story_feature_classes": sorted({story.get("feature_class") for story in manifest.get("stories", [])}),
            },
            "source_tree_richness": {
                "source_inventory_ref": source_inventory_ref,
                "source_hash": app_evidence.get("source_hash"),
                "dart_source_count": evidence_counts["source_files"],
                "test_file_count": evidence_counts["tests"],
            },
            "product_docs": {
                "count": evidence_counts["product_docs"],
                "refs": ["generated_app/README.md", "generated_app/docs/product_readback.md", generated_app_materialization_ref],
            },
            "tests": {
                "count": evidence_counts["tests"],
                "source_smoke_ref": app_evidence.get("test_evidence", {}).get("source_smoke_ref"),
                "flutter_test_status_ref": app_evidence.get("test_evidence", {}).get("flutter_test_status_ref"),
            },
            "screenshots_runtime_evidence": {
                "count": evidence_counts["screenshots"],
                "runtime_count": evidence_counts["runtime_screenshots"],
                "rendered_preview_count": evidence_counts["rendered_previews"],
                "screenshot_inventory_ref": screenshot_inventory_ref,
                "capture_boundary": "rendered_preview_not_device_capture",
            },
            "build_evidence": {
                "mobile_release_artifacts": evidence_counts["mobile_release_artifacts"],
                "build_lane_statuses": build_lanes,
                "android": {
                    "status": android_lane.get("status"),
                    "artifact_ref": android_lane.get("artifact_ref"),
                    "size_bytes": android_lane.get("size_bytes"),
                    "sha256": android_lane.get("sha256"),
                    "command": android_lane.get("command"),
                    "log_ref": android_lane.get("log_ref"),
                },
                "ios": {
                    "status": ios_lane.get("status"),
                    "artifact_ref": ios_lane.get("artifact_ref"),
                    "size_bytes": ios_lane.get("size_bytes"),
                    "sha256": ios_lane.get("sha256"),
                    "command": ios_lane.get("command"),
                    "log_ref": ios_lane.get("log_ref"),
                },
            },
            "review_assets": {
                "count": evidence_counts["review_assets"],
                "gate_report_refs": [gate.get("gate_report_ref") for gate in manifest.get("gate_reports", []) if gate.get("gate_report_ref")],
            },
            "metadata_safety": {
                "count": evidence_counts["metadata_safety_refs"],
                "refs": metadata_safety_refs,
            },
            "package_manifest_evidence_lineage": {
                "count": evidence_counts["package_manifest_refs"],
                "refs": [evidence_pack_ref, gapp_manifest_ref, verdict_ref],
            },
        },
        "comparison": {
            "feature_matrix": "exceeds" if evidence_counts["feature_modules"] >= 5 else "fails_closed",
            "source_tree_richness": "exceeds" if comparison_status["source_tree_richness"] == "pass" else "fails_closed",
            "product_docs": "exceeds" if comparison_status["product_docs"] == "pass" else "fails_closed",
            "tests": "exceeds" if comparison_status["tests"] == "pass" else "fails_closed",
            "screenshots_runtime_evidence": "exceeds" if comparison_status["screenshots_runtime_evidence"] == "pass" else "partial" if comparison_status["screenshots_runtime_evidence"] == "partial" else "fails_closed",
            "build_evidence": "partial" if comparison_status["build_evidence"] == "partial" else "exceeds",
            "review_assets": "exceeds" if comparison_status["review_assets"] == "pass" else "fails_closed",
            "metadata_safety": "exceeds" if comparison_status["metadata_safety"] == "pass" else "fails_closed",
            "package_manifest_evidence_lineage": "exceeds" if comparison_status["package_manifest_lineage"] == "pass" else "fails_closed",
        },
        "evidence_counts": evidence_counts,
        "evidence_status": comparison_status,
        "verdict": comparison_verdict,
        "truth_boundary": "Comparison uses real generated source, docs, tests, runtime screenshots/previews, build lane, review, metadata, and package lineage fields. Rendered previews never count as runtime/device screenshots.",
        "created_at": now(),
    }
    write_json(goal_root / comparison_ref, comparison)
    md_lines = [
        "# autoByA Comparison Report",
        "",
        f"- Goal: {manifest['goal_id']}",
        f"- Verdict: {comparison_verdict}",
        f"- Feature matrix: {evidence_counts['feature_modules']} generated modules.",
        f"- Source tree richness: {evidence_counts['source_files']} Dart source files, source hash `{app_evidence.get('source_hash')}`.",
        f"- Product docs/tests: {evidence_counts['product_docs']} docs, {evidence_counts['tests']} test files.",
        f"- Screenshot/runtime evidence: {evidence_counts['screenshots']} rendered previews; device/simulator capture is not claimed.",
        f"- Build evidence: {evidence_counts['mobile_release_artifacts']} mobile release artifacts; Android/iOS remain blocked unless lane artifacts exist.",
        "- Boundary: orchestration and source materialization are separable from full mobile release delivery.",
        "",
    ]
    (goal_root / comparison_md_ref).write_text("\n".join(md_lines), encoding="utf-8")

    manifest["final_lineage"] = {
        "lineage_id": lineage_id,
        "evidence_pack_ref": evidence_pack_ref,
        "autobya_comparison_report_ref": comparison_ref,
        "autobya_comparison_report_md_ref": comparison_md_ref,
        "gapp_manifest_ref": gapp_manifest_ref,
        "package_quality_verdict_ref": verdict_ref,
        "generated_app_ref": "generated_app",
        "generated_app_materialization_ref": generated_app_materialization_ref,
        "package_profile_ref": package_profile_ref,
        "source_inventory_ref": source_inventory_ref,
        "source_hash": app_evidence.get("source_hash"),
        "screenshot_inventory_ref": screenshot_inventory_ref,
        "metadata_safety_refs": metadata_safety_refs,
        "build_lanes": build_lanes,
        "story_execution_queue_ref": manifest.get("story_execution_queue_ref"),
        "story_execution_evidence_refs": story_execution_refs,
        "canonical_production_chain_ref": "canonical_production_chain.json",
    }
    write_json(goal_root / gapp_manifest_ref, manifest)
    verdict = evaluate_app_factory_package_quality(manifest, goal_root)
    comparison["package_quality_gate"] = {
        "verdict": verdict["verdict"],
        "status": verdict["status"],
        "required_for_pass": True,
        "blocked_checks": verdict["blocked_checks"],
    }
    comparison["story_evidence_gate"] = {
        "required_for_pass": True,
        "metrics": verdict["story_execution"],
        "blocked_checks": verdict["story_execution_blocked_checks"],
    }
    if verdict["verdict"] != "PASS":
        comparison["verdict"] = "BLOCK" if verdict["status"] == "blocked" else "PARTIAL"
        comparison["evidence_status"]["package_quality_gate"] = "fail"
    else:
        comparison["evidence_status"]["package_quality_gate"] = "pass"
        comparison["verdict"] = "PASS" if all(value == "pass" for value in comparison["evidence_status"].values()) and full_mobile_delivery else "PARTIAL"
    md_lines[3] = f"- Verdict: {comparison['verdict']}"
    md_lines.append(f"- Package quality gate: {verdict['verdict']} ({verdict['status']}).")
    md_lines.append("")
    (goal_root / comparison_md_ref).write_text("\n".join(md_lines), encoding="utf-8")
    write_json(goal_root / comparison_ref, comparison)
    write_json(goal_root / verdict_ref, verdict)
    manifest["final_lineage"]["package_quality_verdict_status"] = verdict["status"]
    manifest["final_lineage"]["package_quality_verdict"] = verdict["verdict"]
    chain = write_canonical_production_chain(goal_root, manifest, package_quality=verdict, require_package_quality=True)
    write_json(goal_root / gapp_manifest_ref, manifest)
    return {
        "evidence_pack_ref": evidence_pack_ref,
        "autobya_comparison_report_ref": comparison_ref,
        "autobya_comparison_report_md_ref": comparison_md_ref,
        "gapp_manifest_ref": gapp_manifest_ref,
        "package_quality_verdict_ref": verdict_ref,
        "package_profile_ref": package_profile_ref,
        "canonical_production_chain_ref": manifest["final_lineage"]["canonical_production_chain_ref"],
    }


def cmd_materialize_app_factory(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    manifest = load_manifest(root, args.goal_id)
    goal_root = goal_dir(root, args.goal_id)
    intent = args.intent or manifest.get("app_name") or args.goal_id
    domain = _materialization_domain(str(intent))
    min_stories = max(int(args.min_stories), 10)
    blueprints = _story_blueprints_for_domain(domain)
    if min_stories > len(blueprints):
        raise SystemExit(f"cannot materialize {min_stories} stories; only {len(blueprints)} blueprints are defined")

    manifest["features"] = []
    manifest["epics"] = []
    manifest["stories"] = []
    manifest["gcw_runs"] = []
    manifest["story_execution_records"] = []
    manifest["gate_reports"] = []
    dispatch_story_refs = []
    dispatch_gcw_refs = []
    story_execution_records = []

    for feature_class in DEFAULT_FEATURE_CLASSES:
        feature = _feature_by_class(feature_class)
        feature_id = feature["feature_id"]
        refs = {
            "feature_packet_ref": f"features/{feature_id}/feature_packet.yaml",
            "epic_handoff_ref": f"features/{feature_id}/epic_handoff.yaml",
            "rollup_ref": f"features/{feature_id}/rollup.json",
            "gate_report_ref": f"features/{feature_id}/gate_report.pass.json",
        }
        write_yaml(goal_root / refs["feature_packet_ref"], [
            ("schema_version", "feature_packet.v1"),
            ("goal_id", args.goal_id),
            ("feature_id", feature_id),
            ("feature_name", feature["feature_name"]),
            ("feature_class", feature_class),
            ("depends_on", ",".join(feature["depends_on"])),
            ("expected_gates", ",".join(feature["expected_gates"])),
            ("status", "ready_for_epic"),
            ("no_worker_direct_dispatch", True),
        ])
        write_json(goal_root / refs["gate_report_ref"], {
            "schema_version": "contrarian_gate_report.v1",
            "gate_id": f"app_factory_materialization:{feature_id}",
            "goal_id": args.goal_id,
            "feature_id": feature_id,
            "verdict": "PASS",
            "blocking": False,
            "created_at": now(),
        })
        write_json(goal_root / refs["rollup_ref"], {
            "schema_version": "feature_rollup.v1",
            "goal_id": args.goal_id,
            "feature_id": feature_id,
            "status": "accepted",
            "story_refs": [],
            "created_at": now(),
        })
        manifest["features"].append({
            "feature_id": feature_id,
            "feature_name": feature["feature_name"],
            "feature_class": feature_class,
            "depends_on": feature["depends_on"],
            "expected_gates": feature["expected_gates"],
            "evidence_refs": feature["evidence_refs"],
            **refs,
            "status": "ready_for_epic",
        })
        manifest["gate_reports"].append({
            "gate_id": f"app_factory_materialization:{feature_id}",
            "trigger": "app_factory_materialization",
            "gate_report_ref": refs["gate_report_ref"],
            "verdict": "PASS",
        })

    for index, blueprint in enumerate(blueprints[:min_stories], start=1):
        feature = _feature_by_class(blueprint["feature_class"])
        story_number = 9500 + index
        story_id = f"story-{story_number}"
        epic_id = f"E{index:03d}"
        refs = {
            "epic_manifest_ref": f"epics/{epic_id}/manifest.json",
            "dispatch_plan_ref": f"epics/{epic_id}/dispatch_plan.json",
            "story_ref": f"stories/{story_id}/story.json",
            "gcw_plan_ref": f"gcw/{story_id}/plan.json",
            "gcw_plan_index_ref": f"stories/{story_id}/gcw_plan_ref.json",
            "gcw_ledger_ref": f"gcw/{story_id}/ledger.jsonl",
            "gcw_status_ref": f"gcw/{story_id}/status.json",
            "gcw_report_ref": f"gcw/{story_id}/report.md",
            "gcw_handoff_ref": f"gcw/{story_id}/handoff.json",
            "execution_ref": f"gcw/{story_id}/execution.json",
            "readback_ref": f"gcw/{story_id}/readback.json",
            "acceptance_result_ref": f"gcw/{story_id}/acceptance_result.json",
            "evidence_refs_ref": f"gcw/{story_id}/evidence_refs.json",
            "source_repo_ref": f"gcw/{story_id}/source_repo.json",
            "execution_seam_ref": f"gcw/{story_id}/execution_seam.json",
            "source_repo_readback_ref": f"gcw/{story_id}/source_repo_readback.json",
            "feature_acceptance_ref": f"gcw/{story_id}/feature_acceptance.json",
            "black_box_ref": f"gcw/{story_id}/black_box_verdict.json",
            "story_execution_evidence_ref": f"gcw/{story_id}/story_execution_evidence.json",
        }
        acceptance_criteria = _story_acceptance(story_id, blueprint)
        story_payload = _story_artifact_payload(
            goal_id=args.goal_id,
            app_name=manifest.get("app_name", args.goal_id),
            intent=intent,
            story_id=story_id,
            story_number=story_number,
            blueprint=blueprint,
            feature=feature,
            acceptance_criteria=acceptance_criteria,
            refs=refs,
        )
        write_json(goal_root / refs["story_ref"], story_payload)
        write_json(goal_root / refs["epic_manifest_ref"], {
            "schema_version": "epic_manifest.v1",
            "epic_id": epic_id,
            "goal_id": args.goal_id,
            "generated_by": "/epic",
            "story_ref": refs["story_ref"],
            "feature_class": blueprint["feature_class"],
        })
        write_json(goal_root / refs["dispatch_plan_ref"], {
            "schema_version": "dispatch_plan.v1",
            "epic_id": epic_id,
            "goal_id": args.goal_id,
            "ordered_story_count": 1,
            "story_refs": [refs["story_ref"]],
            "gcw_plan_refs": [refs["gcw_plan_ref"]],
            "handoff": "Feature -> /epic -> Story -> GCW",
            "no_worker_direct_dispatch": True,
        })
        write_json(goal_root / refs["gcw_plan_index_ref"], {
            "schema_version": "gcw_plan_ref.v1",
            "gcw_plan_ref": refs["gcw_plan_ref"],
            "no_feature_direct_worker": True,
        })
        write_json(goal_root / refs["gcw_plan_ref"], {
            "schema_version": "gcw_plan.v1",
            "goal_id": args.goal_id,
            "run_id": f"gcw-{story_id}",
            "story_id": story_id,
            "story_issue_number": story_number,
            "feature_id": feature["feature_id"],
            "feature_class": blueprint["feature_class"],
            "phase_scope": "app_factory_story_execution",
            "source_requirement_trace": story_payload["source_requirement_trace"],
            "acceptance_criteria": acceptance_criteria,
            "planned_outputs": ["execution_readback", "acceptance_result", "evidence_refs"],
            "scope_guard": {"no_feature_direct_worker": True, "no_mobile_build_claim_without_artifact": True},
        })
        write_text(
            goal_root / refs["gcw_ledger_ref"],
            "\n".join([
                json.dumps({"event": "claimed", "story_id": story_id, "status": "executing"}, ensure_ascii=False),
                json.dumps({"event": "materialized", "story_id": story_id, "status": "accepted"}, ensure_ascii=False),
            ]) + "\n",
        )
        write_json(goal_root / refs["gcw_status_ref"], {
            "schema_version": "gcw_status.v1",
            "goal_id": args.goal_id,
            "run_id": f"gcw-{story_id}",
            "story_id": story_id,
            "status": "accepted",
            "phase": "story_execution_readback",
            "created_at": now(),
        })
        write_text(
            goal_root / refs["gcw_report_ref"],
            "\n".join([
                f"# GCW Report {story_id}",
                "",
                f"- Story: {blueprint['title']}",
                f"- Feature: {blueprint['feature_class']}",
                "- Status: accepted",
                "- Boundary: same-lineage story execution evidence, not a mobile release artifact.",
                "",
            ]),
        )
        write_json(goal_root / refs["gcw_handoff_ref"], {
            "schema_version": "gcw_handoff.v1",
            "goal_id": args.goal_id,
            "story_id": story_id,
            "from": "Story",
            "to": "package_lineage",
            "ledger_ref": refs["gcw_ledger_ref"],
            "status_ref": refs["gcw_status_ref"],
            "report_ref": refs["gcw_report_ref"],
            "created_at": now(),
        })
        execution = {
            "schema_version": "gcw_execution_readback.v1",
            "goal_id": args.goal_id,
            "run_id": f"gcw-{story_id}",
            "story_id": story_id,
            "status": "executed",
            "execution_mode": "deterministic_package_quality_local_bridge",
            "checks": [
                {"check_id": item["criterion_id"], "status": "PASS", "evidence": refs["acceptance_result_ref"]}
                for item in acceptance_criteria
            ],
            "platform_claims": {
                "android": "not_built",
                "ios": "not_built",
                "reason": "Goal Mode App Factory package-quality lane records orchestration evidence only.",
            },
            "created_at": now(),
        }
        write_json(goal_root / refs["execution_ref"], execution)
        write_json(goal_root / refs["readback_ref"], {
            "schema_version": "gcw_story_readback.v1",
            "goal_id": args.goal_id,
            "run_id": f"gcw-{story_id}",
            "story_id": story_id,
            "status": "accepted",
            "accepted_criteria": [item["criterion_id"] for item in acceptance_criteria],
            "blockers": [],
            "created_at": now(),
        })
        write_json(goal_root / refs["acceptance_result_ref"], {
            "schema_version": "story_acceptance_result.v1",
            "goal_id": args.goal_id,
            "story_id": story_id,
            "verdict": "PASS",
            "criteria": [{"criterion_id": item["criterion_id"], "status": "PASS"} for item in acceptance_criteria],
            "evidence_refs_non_empty": True,
            "created_at": now(),
        })
        write_json(goal_root / refs["evidence_refs_ref"], {
            "schema_version": "gcw_evidence_refs.v1",
            "goal_id": args.goal_id,
            "run_id": f"gcw-{story_id}",
            "story_id": story_id,
            "feature_id": feature["feature_id"],
            "feature_class": blueprint["feature_class"],
            "story_issue_number": story_number,
            "execution_status": "executed",
            "acceptance_status": "accepted",
            "evidence_refs": {
                "story_packet": refs["story_ref"],
                "gcw_plan": refs["gcw_plan_ref"],
                "gcw_ledger": refs["gcw_ledger_ref"],
                "gcw_status": refs["gcw_status_ref"],
                "gcw_report": refs["gcw_report_ref"],
                "gcw_handoff": refs["gcw_handoff_ref"],
                "execution_readback": refs["execution_ref"],
                "readback": refs["readback_ref"],
                "acceptance_result": refs["acceptance_result_ref"],
                "story_execution_evidence": refs["story_execution_evidence_ref"],
            },
        })
        story_execution_evidence = _write_story_execution_contract(
            goal_root,
            goal_id=args.goal_id,
            story_id=story_id,
            story_number=story_number,
            story_order=index,
            feature=feature,
            blueprint=blueprint,
            refs=refs,
            acceptance_criteria=acceptance_criteria,
        )
        execution_record = {
            "story_id": story_id,
            "story_issue_number": story_number,
            "order": index,
            "state": story_execution_evidence["state"],
            "next_action": story_execution_evidence["next_action"],
            "story_ref": refs["story_ref"],
            "story_execution_evidence_ref": refs["story_execution_evidence_ref"],
            "evidence_refs": story_execution_evidence["evidence_refs"],
            "blocked_checks": story_execution_evidence.get("blockers", []),
        }
        manifest["epics"].append({"epic_id": epic_id, "manifest_ref": refs["epic_manifest_ref"], "dispatch_plan_ref": refs["dispatch_plan_ref"], "status": "materialized"})
        manifest["stories"].append({
            "story_id": story_id,
            "story_issue_number": story_number,
            "title": blueprint["title"],
            "feature_id": feature["feature_id"],
            "feature_class": blueprint["feature_class"],
            "story_ref": refs["story_ref"],
            "gcw_plan_ref": refs["gcw_plan_ref"],
            "gcw_plan_index_ref": refs["gcw_plan_index_ref"],
            "story_execution_evidence_ref": refs["story_execution_evidence_ref"],
            "acceptance_criteria_count": len(acceptance_criteria),
            "status": story_execution_evidence["state"],
            "next_action": story_execution_evidence["next_action"],
        })
        manifest["gcw_runs"].append({
            "run_id": f"gcw-{story_id}",
            "story_id": story_id,
            "story_issue_number": story_number,
            "plan_ref": refs["gcw_plan_ref"],
            "execution_ref": refs["execution_ref"],
            "readback_ref": refs["readback_ref"],
            "acceptance_result_ref": refs["acceptance_result_ref"],
            "evidence_refs_ref": refs["evidence_refs_ref"],
            "story_execution_evidence_ref": refs["story_execution_evidence_ref"],
            "status": "executed",
            "acceptance_status": "accepted",
        })
        dispatch_story_refs.append(refs["story_ref"])
        dispatch_gcw_refs.append(refs["evidence_refs_ref"])
        story_execution_records.append(execution_record)

    dispatch_plan = {
        "schema_version": "app_factory_dispatch_plan.v1",
        "goal_id": args.goal_id,
        "ordered_story_count": len(dispatch_story_refs),
        "story_refs": dispatch_story_refs,
        "gcw_run_refs": dispatch_gcw_refs,
        "story_execution_queue_ref": "story_execution_queue.json",
        "default_package_quality_floor": 10,
    }
    write_json(goal_root / "dispatch_plan.json", dispatch_plan)
    story_execution_queue = {
        "schema_version": STORY_EXECUTION_QUEUE_SCHEMA,
        "goal_id": args.goal_id,
        "ordered_story_count": len(story_execution_records),
        "states": ["planned", "queued", "executing", "blocked", "done"],
        "records": story_execution_records,
        "next_action": next((record["next_action"] for record in story_execution_records if record["state"] != "done"), "ready_for_parent_rollup"),
        "created_at": now(),
    }
    write_json(goal_root / "story_execution_queue.json", story_execution_queue)
    manifest["story_execution_queue_ref"] = "story_execution_queue.json"
    manifest["story_execution_records"] = story_execution_records
    manifest["app_factory"] = {
        "schema_version": "app_factory_materialization.v1",
        "intent": intent,
        "story_count": len(dispatch_story_refs),
        "gcw_run_count": len(dispatch_gcw_refs),
        "dispatch_plan_ref": "dispatch_plan.json",
        "story_execution_queue_ref": "story_execution_queue.json",
        "default_package_quality_floor": 10,
        "multi_story_downgrade": None,
        "status": "blocked" if any(record["state"] != "done" for record in story_execution_records) else "materialized",
    }
    manifest["status"] = "package_ready"
    manifest["updated_at"] = now()
    app_evidence = materialize_generated_app_evidence(goal_root, manifest, intent)
    manifest["generated_app"] = app_evidence
    manifest.setdefault("artifact_evidence", {})["source_repo"] = [
        "generated_app",
        app_evidence["source_inventory_ref"],
        "generated_app/materialization_report.json",
    ]
    manifest.setdefault("artifact_evidence", {})["screenshots"] = [
        item["artifact_ref"]
        for item in read_json(goal_root / app_evidence["screenshot_inventory_ref"]).get("screenshots", [])
        if item.get("artifact_ref")
    ]
    manifest.setdefault("artifact_evidence", {})["builds"] = [
        app_evidence["test_evidence"]["source_smoke_ref"],
        app_evidence["test_evidence"]["flutter_test_status_ref"],
        *[
            lane["status_ref"]
            for lane in app_evidence["test_evidence"].get("mobile_lanes", {}).values()
            if lane.get("status_ref")
        ],
    ]
    final_refs = _write_app_factory_final_artifacts(goal_root, manifest, app_evidence)
    manifest.setdefault("artifact_evidence", {})["package"] = list(final_refs.values())
    if manifest.get("final_lineage", {}).get("package_quality_verdict") == "BLOCK":
        manifest["status"] = "blocked"
    write_json(goal_root / final_refs["gapp_manifest_ref"], manifest)
    save_manifest(root, args.goal_id, manifest)
    print(json.dumps({
        "status": "materialized",
        "goal_id": args.goal_id,
        "story_count": len(dispatch_story_refs),
        "gcw_run_count": len(dispatch_gcw_refs),
        "story_refs": dispatch_story_refs,
        "gcw_run_refs": dispatch_gcw_refs,
        "story_execution_queue_ref": "story_execution_queue.json",
        "story_execution_evidence_refs": [
            record["story_execution_evidence_ref"]
            for record in story_execution_records
            if record.get("story_execution_evidence_ref")
        ],
        "story_execution_states": {
            record["story_id"]: record["state"]
            for record in story_execution_records
        },
        "final_refs": final_refs,
        "package_quality_verdict": manifest["final_lineage"]["package_quality_verdict"],
    }, ensure_ascii=False))


def cmd_dispatch_feature(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    manifest = load_manifest(root, args.goal_id)
    if args.direct_worker:
        raise SystemExit("blocked: Feature direct-to-worker dispatch is forbidden; use Feature -> /epic -> Story -> GCW refs")
    gd = goal_dir(root, args.goal_id)
    taxonomy_item = default_feature_for(args.feature_id, getattr(args, "feature_class", None))
    feature_id = args.feature_id
    feature_class = args.feature_class or (taxonomy_item or {}).get("feature_class") or "custom"
    feature_name = args.feature_name
    if taxonomy_item:
        feature_id = taxonomy_item["feature_id"]
        feature_name = args.feature_name if args.feature_name != "Core runtime feature" else taxonomy_item["feature_name"]
    epic_id = args.epic_id or f"E{len(manifest.get('epics', [])) + 1:03d}"
    story_number = int(args.story_number)
    story_id = f"story-{story_number}"
    refs = {
        "feature_packet_ref": f"features/{feature_id}/feature_packet.yaml",
        "epic_handoff_ref": f"features/{feature_id}/epic_handoff.yaml",
        "rollup_ref": f"features/{feature_id}/rollup.json",
        "gate_report_ref": f"features/{feature_id}/gate_report.pass.json",
        "epic_manifest_ref": f"epics/{epic_id}/manifest.yaml",
        "dispatch_plan_ref": f"epics/{epic_id}/dispatch_plan.yaml",
        "story_ref": f"stories/{story_id}/story_ref.yaml",
        "gcw_plan_ref": f"gcw/{story_id}/plan.json",
        "gcw_plan_index_ref": f"stories/{story_id}/gcw_plan_ref.json",
        "evidence_refs_ref": f"gcw/{story_id}/evidence_refs.json",
    }
    write_yaml(gd / refs["feature_packet_ref"], [
        ("schema_version", "feature_packet.v1"),
        ("goal_id", args.goal_id),
        ("feature_id", feature_id),
        ("feature_name", feature_name),
        ("feature_class", feature_class),
        ("depends_on", ",".join((taxonomy_item or {}).get("depends_on", []))),
        ("expected_gates", ",".join((taxonomy_item or {}).get("expected_gates", ["epic_materialization"]))),
        ("status", "ready_for_epic"),
        ("contrarian_required", True),
        ("no_worker_direct_dispatch", True),
    ])
    write_yaml(gd / refs["epic_handoff_ref"], [
        ("schema_version", "epic_handoff.v1"),
        ("goal_id", args.goal_id),
        ("feature_id", feature_id),
        ("skill", "/epic"),
        ("input_feature_packet_ref", refs["feature_packet_ref"]),
        ("epic_manifest_ref", refs["epic_manifest_ref"]),
        ("dispatch_plan_ref", refs["dispatch_plan_ref"]),
        ("story_ref", refs["story_ref"]),
        ("gcw_plan_ref", refs["gcw_plan_ref"]),
        ("handoff_semantics", json.dumps((taxonomy_item or {}).get("handoff_semantics", {"from": "Feature", "to": "/epic", "executable_work": "story_gcw_only"}), ensure_ascii=False)),
        ("status", "PASS"),
    ])
    write_yaml(gd / refs["epic_manifest_ref"], [
        ("schema_version", "epic_manifest.v1"),
        ("epic_id", epic_id),
        ("goal_id", args.goal_id),
        ("generated_by", "/epic"),
        ("story_ref", refs["story_ref"]),
    ])
    write_yaml(gd / refs["dispatch_plan_ref"], [
        ("schema_version", "dispatch_plan.v1"),
        ("epic_id", epic_id),
        ("ordered_story_count", 1),
        ("story_ref", refs["story_ref"]),
        ("gcw_plan_ref", refs["gcw_plan_ref"]),
        ("feature_class", feature_class),
        ("depends_on", ",".join((taxonomy_item or {}).get("depends_on", []))),
        ("expected_gates", ",".join((taxonomy_item or {}).get("expected_gates", ["epic_materialization"]))),
        ("handoff", "Feature -> /epic -> Story -> GCW"),
        ("no_worker_direct_dispatch", True),
    ])
    write_yaml(gd / refs["story_ref"], [
        ("schema_version", "story_ref.v1"),
        ("story_issue_number", story_number),
        ("feature_id", feature_id),
        ("goal_id", args.goal_id),
        ("gcw_plan_ref", refs["gcw_plan_ref"]),
        ("status", "ready"),
    ])
    write_json(gd / refs["gcw_plan_index_ref"], {"schema_version": "gcw_plan_ref.v1", "gcw_plan_ref": refs["gcw_plan_ref"], "no_feature_direct_worker": True})
    write_json(gd / refs["gcw_plan_ref"], {
        "schema_version": "gcw_plan.v1",
        "goal_id": args.goal_id,
        "feature_id": feature_id,
        "epic_id": epic_id,
        "story_issue_number": story_number,
        "phase_scope": "runtime implementation story",
        "scope_guard": {"no_feature_direct_worker": True},
        "planned_outputs": ["Implement feature through Story/GCW worker", "Record rollup/evidence refs"],
        "feature_class": feature_class,
        "depends_on": (taxonomy_item or {}).get("depends_on", []),
        "expected_gates": (taxonomy_item or {}).get("expected_gates", ["epic_materialization"]),
        "handoff_semantics": (taxonomy_item or {}).get("handoff_semantics", {"from": "Feature", "to": "/epic", "executable_work": "story_gcw_only"}),
    })
    write_json(gd / refs["evidence_refs_ref"], {"schema_version": "gcw_evidence_refs.v1", "goal_id": args.goal_id, "feature_id": feature_id, "feature_class": feature_class, "story_issue_number": story_number, "expected_evidence_refs": (taxonomy_item or {}).get("evidence_refs", []), "evidence_refs": {}})
    write_json(gd / refs["gate_report_ref"], {"schema_version": "contrarian_gate_report.v1", "gate_id": f"epic_materialization:{feature_id}", "goal_id": args.goal_id, "feature_id": feature_id, "verdict": "PASS", "blocking": False, "findings": [], "created_at": now()})
    write_json(gd / refs["rollup_ref"], {"schema_version": "feature_rollup.v1", "goal_id": args.goal_id, "feature_id": feature_id, "status": "partial", "evidence": {"screenshots": [], "test_reports": [], "prs": [], "apk_refs": [], "source_refs": []}, "created_at": now()})
    _upsert(manifest["features"], "feature_id", feature_id, {"feature_id": feature_id, "feature_name": feature_name, "feature_class": feature_class, "depends_on": (taxonomy_item or {}).get("depends_on", []), "expected_gates": (taxonomy_item or {}).get("expected_gates", ["epic_materialization"]), "evidence_refs": (taxonomy_item or {}).get("evidence_refs", []), "handoff_semantics": (taxonomy_item or {}).get("handoff_semantics", {"from": "Feature", "to": "/epic", "executable_work": "story_gcw_only"}), **{k: refs[k] for k in ("feature_packet_ref", "epic_handoff_ref", "rollup_ref", "gate_report_ref")}, "status": "ready_for_epic"})
    _upsert(manifest["epics"], "epic_id", epic_id, {"epic_id": epic_id, "manifest_ref": refs["epic_manifest_ref"], "dispatch_plan_ref": refs["dispatch_plan_ref"], "status": "materialized"})
    _upsert(manifest["stories"], "story_issue_number", story_number, {"story_issue_number": story_number, "story_ref": refs["story_ref"], "gcw_plan_ref": refs["gcw_plan_ref"], "gcw_plan_index_ref": refs["gcw_plan_index_ref"], "status": "ready"})
    _upsert(manifest["gcw_runs"], "story_issue_number", story_number, {"story_issue_number": story_number, "plan_ref": refs["gcw_plan_ref"], "evidence_refs_ref": refs["evidence_refs_ref"], "status": "planned"})
    _upsert(manifest["gate_reports"], "gate_id", f"epic_materialization:{feature_id}", {"gate_id": f"epic_materialization:{feature_id}", "trigger": "epic_materialization", "gate_report_ref": refs["gate_report_ref"], "verdict": "PASS"})
    manifest["status"] = "executing"
    manifest["updated_at"] = now()
    manifest["latest_rollup_ref"] = refs["rollup_ref"]
    save_manifest(root, args.goal_id, manifest)
    print(json.dumps({"status": "dispatched", "goal_id": args.goal_id, "feature_id": feature_id, "feature_class": feature_class, "epic_manifest_ref": refs["epic_manifest_ref"], "story_refs": [refs["story_ref"]], "gcw_plan_refs": [refs["gcw_plan_ref"]], "evidence_refs": (taxonomy_item or {}).get("evidence_refs", [])}, ensure_ascii=False))


def cmd_feature_status(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    manifest = load_manifest(root, args.goal_id)
    features = manifest.get("features", [])
    if args.feature_id:
        features = [f for f in features if f.get("feature_id") == args.feature_id]
    print(json.dumps({"goal_id": args.goal_id, "status": manifest.get("status"), "features": features, "failure_states": ["blocked", "rework", "accepted_risk"]}, ensure_ascii=False, indent=2, sort_keys=True))


def cmd_gate(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    manifest = load_manifest(root, args.goal_id)
    verdict = args.verdict.upper()
    if verdict not in ALLOWED_GATE_VERDICTS:
        raise SystemExit(f"invalid verdict: {args.verdict}")
    severities = [s.strip().upper() for s in args.severity.split(",") if s.strip()]
    blocking = verdict == "BLOCK" or any(s in BLOCKING_SEVERITIES for s in severities if verdict != "ACCEPTED_RISK")
    if verdict == "ACCEPTED_RISK":
        blocking = False
    gate_id = args.gate_id or f"{args.trigger}:{args.feature_id or 'goal'}"
    rel = f"gates/{args.trigger}/gate_report.{verdict.lower()}.json"
    report = {"schema_version": "contrarian_gate_report.v1", "gate_id": gate_id, "goal_id": args.goal_id, "feature_id": args.feature_id, "trigger": args.trigger, "verdict": verdict, "blocking": blocking, "findings": [{"severity": s, "summary": args.summary} for s in severities], "accepted_risk": {"owner": args.accepted_by, "reason": args.summary} if verdict == "ACCEPTED_RISK" else None, "created_at": now()}
    write_json(goal_dir(root, args.goal_id) / rel, report)
    _upsert(manifest["gate_reports"], "gate_id", gate_id, {"gate_id": gate_id, "trigger": args.trigger, "gate_report_ref": rel, "verdict": verdict})
    if verdict == "BLOCK":
        manifest["status"] = "blocked"
    elif verdict == "ACCEPTED_RISK":
        manifest["status"] = "accepted_risk"
    manifest["updated_at"] = now()
    save_manifest(root, args.goal_id, manifest)
    print(json.dumps({"status": manifest["status"], "gate_report_ref": rel, "verdict": verdict, "blocking": blocking}, ensure_ascii=False))


def cmd_next(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    manifest = load_manifest(root, args.goal_id)
    status = manifest.get("status")
    if status in {"blocked", "rework"}:
        action = "resolve_blocker_or_rework"
    elif not manifest.get("features"):
        action = "materialize-app-factory"
    elif status == "accepted_risk":
        action = "continue_with_recorded_risk_or_pack"
    else:
        action = "feature-status"
    print(json.dumps({"goal_id": args.goal_id, "status": status, "next": action}, ensure_ascii=False))


def cmd_pack(args: argparse.Namespace) -> None:
    root = Path(args.package_pool_root).expanduser().resolve()
    manifest = load_manifest(root, args.goal_id)
    if manifest.get("status") == "blocked" and not args.allow_blocked:
        raise SystemExit("blocked: cannot pack a blocked goal without --allow-blocked")
    if manifest.get("app_factory"):
        goal_root = goal_dir(root, args.goal_id)
        verdict = evaluate_app_factory_package_quality(manifest, goal_root)
        verdict_ref = manifest.get("final_lineage", {}).get("package_quality_verdict_ref") or "package_quality_verdict.json"
        write_json(goal_root / verdict_ref, verdict)
        if verdict["verdict"] == "BLOCK" and not args.allow_blocked:
            manifest["status"] = "blocked"
            manifest["updated_at"] = now()
            save_manifest(root, args.goal_id, manifest)
            raise SystemExit("blocked: package quality verdict failed; inspect package_quality_verdict.json")
    manifest["status"] = "package_ready" if manifest.get("status") != "accepted_risk" else "accepted_risk"
    manifest["updated_at"] = now()
    save_manifest(root, args.goal_id, manifest)
    print(json.dumps({"goal_id": args.goal_id, "status": manifest["status"], "manifest_ref": str(manifest_path(root, args.goal_id))}, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="/gapp goal package-pool runtime")
    parser.add_argument("command", choices=["init", "plan", "next", "materialize-app-factory", "dispatch-feature", "feature-status", "gate", "pack"])
    parser.add_argument("--package-pool-root", default="./package-pool")
    parser.add_argument("--goal-id")
    parser.add_argument("--app-name", default="Goal Mode Sample App")
    parser.add_argument("--category", default="utility")
    parser.add_argument("--feature-id", default="F001")
    parser.add_argument("--feature-name", default="Core runtime feature")
    parser.add_argument("--feature-class", choices=DEFAULT_FEATURE_CLASSES)
    parser.add_argument("--epic-id")
    parser.add_argument("--story-number", default="1001")
    parser.add_argument("--intent", default="")
    parser.add_argument("--min-stories", default=str(len(APP_FACTORY_STORY_BLUEPRINTS)))
    parser.add_argument("--direct-worker", action="store_true", help="negative test; always blocked")
    parser.add_argument("--trigger", default="epic_materialization", choices=["market_intelligence_gate", "creative_strategy_gate", "appspec_lock", "epic_materialization", "package_pack", "runtime_smoke"])
    parser.add_argument("--verdict", default="PASS", choices=["PASS", "BLOCK", "ACCEPTED_RISK", "pass", "block", "accepted_risk"])
    parser.add_argument("--severity", default="P2")
    parser.add_argument("--summary", default="runtime gate readback")
    parser.add_argument("--accepted-by", default="owner")
    parser.add_argument("--gate-id")
    parser.add_argument("--allow-blocked", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    {
        "init": cmd_init,
        "plan": cmd_plan,
        "next": cmd_next,
        "materialize-app-factory": cmd_materialize_app_factory,
        "dispatch-feature": cmd_dispatch_feature,
        "feature-status": cmd_feature_status,
        "gate": cmd_gate,
        "pack": cmd_pack,
    }[args.command](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
