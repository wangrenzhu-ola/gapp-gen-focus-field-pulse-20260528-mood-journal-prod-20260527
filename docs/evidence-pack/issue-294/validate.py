#!/usr/bin/env python3
"""Validate Issue #294 EvidencePack contract."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARTIFACT = ROOT / "evidence-pack-contract.json"
REQUIRED_CATEGORIES = {
    "GS-LIGHT-CONTENT",
    "GS-UTILITY",
    "GS-SUBSCRIPTION-IAP",
    "GS-ASSET-HEAVY",
    "GS-BOUNDARY-FAILURE",
}
REQUIRED_DIMENSIONS = {
    "source_commit",
    "build_or_config_log",
    "bundle_version",
    "icon_launch_assets",
    "storekit_iap",
    "metadata_listing",
    "failure_recovery",
    "manual_intervention_minutes",
}
REQUIRED_SCHEMA_FIELDS = {
    "evidence_pack_id",
    "sample_id",
    "sample_category_id",
    "package_profile_ref",
    "package_pipeline_ref",
    "source_refs",
    "artifact_refs",
    "comparison_results",
    "manual_intervention_windows",
    "blockers",
    "overall_result",
    "created_at",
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
    text = ARTIFACT.read_text(encoding="utf-8")
    artifact = json.loads(text)
    errors: list[str] = []

    categories = {item.get("id") for item in artifact.get("golden_sample_categories", [])}
    missing_categories = REQUIRED_CATEGORIES - categories
    if missing_categories:
        errors.append(f"missing golden sample categories: {sorted(missing_categories)}")

    for category in artifact.get("golden_sample_categories", []):
        if not category.get("minimum_evidence"):
            errors.append(f"{category.get('id')}: missing minimum_evidence")
        if "manual_intervention_windows" not in category.get("minimum_evidence", []):
            errors.append(f"{category.get('id')}: must require manual_intervention_windows")

    dimensions = {item.get("id") for item in artifact.get("comparison_dimensions", [])}
    missing_dimensions = REQUIRED_DIMENSIONS - dimensions
    if missing_dimensions:
        errors.append(f"missing comparison dimensions: {sorted(missing_dimensions)}")

    observed_fields = set(artifact.get("evidence_pack_schema", {}).get("required_fields", []))
    missing_fields = REQUIRED_SCHEMA_FIELDS - observed_fields
    if missing_fields:
        errors.append(f"evidence pack schema missing fields: {sorted(missing_fields)}")

    policy = artifact.get("manual_intervention_policy", {})
    if policy.get("single_package_budget_minutes") != 30:
        errors.append("manual_intervention_policy.single_package_budget_minutes must be 30")
    observed_window_fields = set(policy.get("required_window_fields", []))
    missing_window_fields = REQUIRED_WINDOW_FIELDS - observed_window_fields
    if missing_window_fields:
        errors.append(f"manual window schema missing fields: {sorted(missing_window_fields)}")
    if "machine" not in " ".join(policy.get("excluded_from_manual_minutes", [])).lower():
        errors.append("excluded_from_manual_minutes must explicitly exclude machine time")

    safety_text = json.dumps(artifact, ensure_ascii=False).lower()
    for phrase in ["signing", "asc", "payment", "blocker", "manual"]:
        if phrase not in safety_text:
            errors.append(f"missing safety/manual phrase: {phrase}")

    for pattern in FORBIDDEN_SECRET_PATTERNS:
        if re.search(pattern, text):
            errors.append(f"forbidden secret-like pattern found: {pattern}")

    if errors:
        print("Issue #294 EvidencePack validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(
        "Issue #294 EvidencePack validation passed: "
        f"{len(categories)} categories, {len(dimensions)} dimensions, "
        f"{len(observed_fields)} schema fields"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
