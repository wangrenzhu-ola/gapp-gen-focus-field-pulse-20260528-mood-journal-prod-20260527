#!/usr/bin/env python3
"""Validate Issue #299 gap closeout artifact.

Docs/contracts-only guard. It must not call network, Flutter, Xcode, signing,
ASC/account, payment, MFA, or legacy autoByA code.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARTIFACT = ROOT / "gap-closeout.json"
REQUIRED_GAPS = {"GAP-299-001", "GAP-299-002", "GAP-299-003"}
REQUIRED_OWNERS = {"#291", "#292", "#293", "#294"}
ALLOWED_IMPACTS = {
    "blocks_direct_reuse",
    "blocks_acceptance",
    "learning_enhancement",
    "manual_sensitive_blocker",
}
ALLOWED_GATE_TYPES = {
    "contract_required",
    "pipeline_gate_required",
    "learning_gate_required",
    "evidence_gate_required",
    "manual_owner_review",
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

    gaps = artifact.get("gaps", [])
    ids = {gap.get("id") for gap in gaps}
    if len(ids) != len(gaps):
        errors.append("duplicate gap id")
    missing = REQUIRED_GAPS - ids
    if missing:
        errors.append(f"missing required explicit gaps: {sorted(missing)}")

    seen_owners: set[str] = set()
    for gap in gaps:
        gap_id = gap.get("id", "<missing>")
        impact = gap.get("blocker_impact")
        if impact not in ALLOWED_IMPACTS:
            errors.append(f"{gap_id}: invalid blocker_impact {impact!r}")
        if not gap.get("evidence_anchors"):
            errors.append(f"{gap_id}: missing evidence_anchors")
        owners = gap.get("downstream_owners", [])
        if not owners:
            errors.append(f"{gap_id}: missing downstream_owners")
        for owner in owners:
            issue = owner.get("issue")
            seen_owners.add(issue)
            if issue not in REQUIRED_OWNERS:
                errors.append(f"{gap_id}: unexpected downstream owner {issue!r}")
            if not owner.get("responsibility"):
                errors.append(f"{gap_id}: owner {issue} missing responsibility")
        gates = gap.get("acceptance_gates", [])
        if not gates:
            errors.append(f"{gap_id}: missing acceptance_gates")
        for gate in gates:
            if gate.get("type") not in ALLOWED_GATE_TYPES:
                errors.append(f"{gap_id}: invalid gate type {gate.get('type')!r}")
            if not gate.get("gate"):
                errors.append(f"{gap_id}: empty gate text")

    missing_owners = REQUIRED_OWNERS - seen_owners
    if missing_owners:
        errors.append(f"required downstream owners not covered: {sorted(missing_owners)}")

    for pattern in FORBIDDEN_SECRET_PATTERNS:
        if re.search(pattern, text):
            errors.append(f"forbidden secret-like pattern found: {pattern}")

    if errors:
        print("Issue #299 gap closeout validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"Issue #299 gap closeout validation passed: {len(gaps)} gaps, owners {sorted(seen_owners)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
