#!/usr/bin/env python3
"""Validate Story #51 GS-UTILITY EvidencePack."""

from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[2]
PACK = ROOT / "evidence-packs" / "gs-utility-evidence-pack.json"
CONTRACT = ROOT.parent / "issue-294" / "evidence-pack-contract.json"
ALLOWED_OVERALL_RESULTS = {"pass", "fail", "blocked", "not_run"}
REQUIRED_COMPARISON_DIMENSIONS = {
    "source_commit",
    "build_or_config_log",
    "bundle_version",
    "icon_launch_assets",
    "storekit_iap",
    "metadata_listing",
    "failure_recovery",
    "manual_intervention_minutes",
}
REQUIRED_ACCEPTANCE_FLAGS = {
    "gs_utility_full_evidence_pack",
    "old_new_refs",
    "config_build_logs",
    "bundle_version",
    "assets",
    "metadata",
    "failure_recovery",
    "manual_minutes",
}
REQUIRED_WINDOW_FIELDS = {
    "window_id",
    "actor_role",
    "reason",
    "started_at",
    "ended_at",
    "minutes",
    "excluded_machine_time",
    "evidence_ref",
}
FORBIDDEN_SECRET_PATTERNS = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"(?i)api[_-]?key\s*[:=]\s*['\"][^'\"]+",
    r"(?i)(token|password|cookie|csrf)\s*[:=]\s*['\"][^'\"]+",
    r"/Users/[^\s|`]+/Library/MobileDevice/Provisioning Profiles/[^\s|`]+",
]


def main() -> int:
    text = PACK.read_text(encoding="utf-8")
    pack = json.loads(text)
    errors: list[str] = []

    if pack.get("sample_category_id") != "GS-UTILITY":
        errors.append("sample_category_id must be GS-UTILITY")
    if pack.get("overall_result") not in ALLOWED_OVERALL_RESULTS:
        errors.append("overall_result must match the EvidencePack contract enum")

    source_refs = pack.get("source_refs", {})
    if not source_refs.get("old_tool", {}).get("commit"):
        errors.append("old_tool commit ref is required")
    if not source_refs.get("new_pipeline", {}).get("commit"):
        errors.append("new_pipeline commit ref is required")

    artifact_refs = pack.get("artifact_refs", {})
    for key in ["config_logs", "bundle_version", "assets", "metadata", "failure_recovery"]:
        if not artifact_refs.get(key):
            errors.append(f"artifact_refs.{key} is required")
    asset_refs = artifact_refs.get("assets") or []
    for asset_ref in asset_refs:
        manifest_path = asset_ref.get("path")
        if not manifest_path:
            errors.append("artifact_refs.assets[].path is required")
            continue
        resolved_manifest = REPO_ROOT / manifest_path
        if not resolved_manifest.is_file():
            errors.append(f"asset manifest does not exist: {manifest_path}")
            continue
        asset_manifest = json.loads(resolved_manifest.read_text(encoding="utf-8"))
        if asset_manifest.get("verdict") != "ready":
            errors.append(f"asset manifest must be ready: {manifest_path}")
        assets = asset_manifest.get("assets") or []
        if not assets:
            errors.append(f"asset manifest has no assets: {manifest_path}")
        for entry in assets:
            for field in ["path", "sha256", "size", "dimensions", "source", "role"]:
                if field not in entry:
                    errors.append(f"asset manifest entry missing {field}: {entry.get('path')}")
            dimensions = entry.get("dimensions") or {}
            if not dimensions.get("width") or not dimensions.get("height"):
                errors.append(f"asset manifest entry missing readable dimensions: {entry.get('path')}")
        counts = asset_manifest.get("counts") or {}
        if counts.get("icon", 0) < 1:
            errors.append("asset manifest must include at least one icon")
        if counts.get("launch_image", 0) < 1:
            errors.append("asset manifest must include a launch image")
        if counts.get("runtime_store_screenshot", 0) < 4:
            errors.append("asset manifest must include at least four runtime/store screenshots")

    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    contract_overall = contract.get("evidence_pack_schema", {}).get("fields", {}).get("overall_result", "")
    if "pass, fail, blocked, or not_run" not in contract_overall:
        errors.append("canonical EvidencePack contract enum text changed; update Story #51 validator")

    observed_dimensions = {item.get("dimension_id") for item in pack.get("comparison_results", [])}
    missing_dimensions = REQUIRED_COMPARISON_DIMENSIONS - observed_dimensions
    if missing_dimensions:
        errors.append(f"missing comparison dimensions: {sorted(missing_dimensions)}")

    acceptance = pack.get("acceptance_readback", {})
    for flag in REQUIRED_ACCEPTANCE_FLAGS:
        if acceptance.get(flag) is not True:
            errors.append(f"acceptance_readback.{flag} must be true")

    manual_windows = pack.get("manual_intervention_windows", [])
    if not manual_windows:
        errors.append("manual_intervention_windows are required")
    total_minutes = 0
    for window in manual_windows:
        missing = REQUIRED_WINDOW_FIELDS - set(window)
        if missing:
            errors.append(f"{window.get('window_id', '<unknown>')} missing fields: {sorted(missing)}")
        total_minutes += int(window.get("minutes", 0))
        excluded = " ".join(window.get("excluded_machine_time", []))
        if "test" not in excluded.lower() and "validation" not in excluded.lower() and "runtime" not in excluded.lower():
            errors.append(f"{window.get('window_id')}: excluded_machine_time must name machine/runtime work")
    if total_minutes > 30:
        errors.append(f"manual minutes exceed budget: {total_minutes}")

    blockers = pack.get("blockers", [])
    if not any(item.get("owner") == "manual_sensitive_blocker" for item in blockers):
        errors.append("manual_sensitive_blocker rollup is required")
    if not any(item.get("code") == "sensitive_auth_field" for item in blockers):
        errors.append("sensitive_auth_field blocker is required")

    for pattern in FORBIDDEN_SECRET_PATTERNS:
        if re.search(pattern, text):
            errors.append(f"forbidden secret-like pattern found: {pattern}")

    if errors:
        print("Story #51 EvidencePack validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(
        "Story #51 EvidencePack validation passed: "
        f"{pack['sample_id']} with {len(observed_dimensions)} dimensions, "
        f"{total_minutes} manual minutes"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
