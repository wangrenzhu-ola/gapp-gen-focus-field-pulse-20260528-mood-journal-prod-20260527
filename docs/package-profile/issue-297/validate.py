#!/usr/bin/env python3
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
artifact = json.loads((ROOT / "package-profile-field-matrix.json").read_text())
allowed = set(artifact["allowed_classifications"])
rows = artifact["rows"]
row_by_id = {row["id"]: row for row in rows}
required_topics = {"Feishu/Bitable", "Batch queue", "Input fields", "Manual steps", "Failure recovery"}
errors = []

if len(row_by_id) != len(rows):
    errors.append("duplicate row id")

for row in rows:
    if row.get("classification") not in allowed:
        errors.append(f"{row['id']}: invalid classification {row.get('classification')!r}")
    if not row.get("evidence_anchors"):
        errors.append(f"{row['id']}: missing evidence anchors")
    if not row.get("source_area"):
        errors.append(f"{row['id']}: missing source_area")
    if row["classification"] == "blocked" and row.get("package_profile_target"):
        errors.append(f"{row['id']}: blocked rows must not define package_profile_target")

coverage = artifact.get("coverage", {})
missing_topics = required_topics - set(coverage)
if missing_topics:
    errors.append(f"missing coverage topics: {sorted(missing_topics)}")

for topic, ids in coverage.items():
    if not ids:
        errors.append(f"{topic}: empty coverage row list")
    for row_id in ids:
        if row_id not in row_by_id:
            errors.append(f"{topic}: unknown row id {row_id}")

if errors:
    print("Issue #297 artifact validation failed:")
    for e in errors:
        print(f"- {e}")
    raise SystemExit(1)

print(f"Issue #297 artifact validation passed: {len(rows)} rows, {len(coverage)} coverage topics")
