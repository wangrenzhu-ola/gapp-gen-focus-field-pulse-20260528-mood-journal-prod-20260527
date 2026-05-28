#!/usr/bin/env python3
"""Validate the Issue #298 PackagePipeline archive matrix.

This is a documentation/schema guard only. It must not run Flutter/Xcode,
package builds, signing, ASC/account, MFA, payment, or old autoByA code.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "docs" / "analysis" / "issue-298-package-pipeline-matrix.md"

REQUIRED_REUSE = {
    "reuse_as_reference",
    "rewrite_as_adapter",
    "manual_sensitive_blocker",
    "not_applicable",
    "source_gap",
}
REQUIRED_AUTOMATION = {"automated", "adapter_needed", "manual_blocker"}
REQUIRED_AREAS = [
    "Flutter/iOS package",
    "StoreKit/IAP",
    "Assets/material pack",
    "Build/Xcode/archive/export",
    "Git/checkpoint/recovery",
]
FORBIDDEN_SECRET_PATTERNS = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"(?i)api[_-]?key\s*[:=]\s*['\"][^'\"]+",
    r"(?i)token\s*[:=]\s*['\"][^'\"]+",
    r"(?i)password\s*[:=]\s*['\"][^'\"]+",
    r"/Users/[^\s|`]+/Library/MobileDevice/Provisioning Profiles/[^\s|`]+",
]


def table_rows(text: str, prefix: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith(f"| {prefix}")]


def main() -> int:
    text = MATRIX.read_text(encoding="utf-8")
    matrix_rows = table_rows(text, "PP-")
    gate_rows = table_rows(text, "G-")
    assert len(matrix_rows) >= 13, f"expected >=13 matrix/downstream PP rows, got {len(matrix_rows)}"
    assert len(gate_rows) >= 12, f"expected >=12 gate rows, got {len(gate_rows)}"

    for term in REQUIRED_REUSE | REQUIRED_AUTOMATION:
        assert term in text, f"missing enum term: {term}"
    for area in REQUIRED_AREAS:
        assert area in text, f"missing acceptance area: {area}"

    for row_id in [f"PP-{i:03d}" for i in range(1, 14)]:
        assert row_id in text, f"missing row id {row_id}"
    for gate_id in [f"G-{i:02d}" for i in range(0, 12)]:
        assert gate_id in text, f"missing gate id {gate_id}"

    required_phrases = [
        "execution allowed=false",
        "owner review before adapter=true",
        "No IPA/APK generation",
        "no certificates, provisioning profiles, ASC/account/MFA/payment operation",
        "manual_sensitive_blocker",
        "Backlink comment payloads",
    ]
    for phrase in required_phrases:
        assert phrase in text, f"missing required phrase: {phrase}"

    for pattern in FORBIDDEN_SECRET_PATTERNS:
        assert not re.search(pattern, text), f"forbidden secret-like pattern found: {pattern}"

    print(
        "Issue #298 matrix validation passed: "
        f"{len(matrix_rows)} PP rows/downstream rows, {len(gate_rows)} gates"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
