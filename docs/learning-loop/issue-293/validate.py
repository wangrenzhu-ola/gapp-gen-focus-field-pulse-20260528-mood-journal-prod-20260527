#!/usr/bin/env python3
"""Validate Issue #293 LearningLoop contract."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARTIFACT = ROOT / "learning-loop-contract.json"
REQUIRED_TOP = {"case_card_schema", "rule_card_schema", "golden_replay_schema", "manual_diff_to_rule_flow"}
REQUIRED_CASE_FIELDS = {
    "case_id",
    "source",
    "diff_summary",
    "business_intent",
    "sensitive_review",
    "status",
}
REQUIRED_RULE_FIELDS = {
    "rule_id",
    "derived_from_cases",
    "trigger_conditions",
    "action_plan",
    "counterexamples",
    "promotion_gates",
    "status",
    "version",
}
REQUIRED_REPLAY_FIELDS = {
    "replay_id",
    "rule_id",
    "case_id",
    "sample_id",
    "expected_dimensions",
    "observed_dimensions",
    "manual_intervention_windows",
    "result",
    "blockers",
}
FORBIDDEN_SECRET_PATTERNS = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"(?i)api[_-]?key\s*[:=]\s*['\"][^'\"]+",
    r"(?i)(token|password|cookie|csrf)\s*[:=]\s*['\"][^'\"]+",
]


def main() -> int:
    text = ARTIFACT.read_text(encoding="utf-8")
    artifact = json.loads(text)
    errors: list[str] = []

    missing_top = REQUIRED_TOP - set(artifact)
    if missing_top:
        errors.append(f"missing top-level sections: {sorted(missing_top)}")

    enums = artifact.get("enums", {})
    for enum_name in ["case_status", "rule_status", "promotion_gate", "replay_result"]:
        values = enums.get(enum_name, [])
        if len(values) < 3:
            errors.append(f"enum {enum_name} has too few values")

    case_required = set(artifact.get("case_card_schema", {}).get("required_fields", []))
    rule_required = set(artifact.get("rule_card_schema", {}).get("required_fields", []))
    replay_required = set(artifact.get("golden_replay_schema", {}).get("required_fields", []))
    for label, required, observed in [
        ("case", REQUIRED_CASE_FIELDS, case_required),
        ("rule", REQUIRED_RULE_FIELDS, rule_required),
        ("replay", REQUIRED_REPLAY_FIELDS, replay_required),
    ]:
        missing = required - observed
        if missing:
            errors.append(f"{label} schema missing required fields: {sorted(missing)}")

    flow = artifact.get("manual_diff_to_rule_flow", [])
    if len(flow) < 6:
        errors.append("manual_diff_to_rule_flow must include capture through owner approval")
    for index, step in enumerate(flow, start=1):
        if step.get("step") != index:
            errors.append(f"flow step {index}: non-sequential step value {step.get('step')!r}")
        if not step.get("production_contamination_guard"):
            errors.append(f"flow step {index}: missing production_contamination_guard")

    guard_text = json.dumps(artifact, ensure_ascii=False)
    for phrase in ["draft", "quarantined", "approved", "versioned", "production"]:
        if phrase not in guard_text:
            errors.append(f"missing contamination-guard phrase: {phrase}")

    for pattern in FORBIDDEN_SECRET_PATTERNS:
        if re.search(pattern, text):
            errors.append(f"forbidden secret-like pattern found: {pattern}")

    if errors:
        print("Issue #293 LearningLoop validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(
        "Issue #293 LearningLoop validation passed: "
        f"{len(case_required)} case fields, {len(rule_required)} rule fields, "
        f"{len(replay_required)} replay fields, {len(flow)} flow steps"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
