#!/usr/bin/env python3
"""Focused smoke for Story #222 Goal Mode default Feature taxonomy."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "skills" / "gapp" / "references" / "goal_mode_runtime.py"
EXPECTED_CLASSES = [
    "market_intelligence",
    "creative_strategy",
    "product_functionality",
    "metadata_materials",
    "review_safety",
    "full_acceptance",
    "packaging_presubmit",
]


def run(*args: str, allow_fail: bool = False) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([sys.executable, str(RUNTIME), *args], text=True, capture_output=True)
    if not allow_fail and result.returncode != 0:
        raise AssertionError(f"command failed {args}:\nSTDOUT={result.stdout}\nSTDERR={result.stderr}")
    return result


def read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="gapp-taxonomy-") as tmp:
        pool = Path(tmp) / "package-pool"
        created = json.loads(run("init", "--package-pool-root", str(pool), "--goal-id", "GLG-TAXONOMY-SMOKE", "--app-name", "Taxonomy Smoke").stdout)
        goal_id = created["goal_id"]
        run("plan", "--package-pool-root", str(pool), "--goal-id", goal_id)
        manifest_path = pool / "goals" / goal_id / "manifest.json"
        manifest = read_json(manifest_path)
        taxonomy = manifest.get("feature_taxonomy") or {}
        assert taxonomy.get("ordered_feature_classes") == EXPECTED_CLASSES, taxonomy
        assert manifest.get("plan", {}).get("default_feature_classes") == EXPECTED_CLASSES, manifest.get("plan")
        features = taxonomy.get("features") or []
        assert len(features) == len(EXPECTED_CLASSES), features
        by_class = {f["feature_class"]: f for f in features}
        for index, cls in enumerate(EXPECTED_CLASSES, start=1):
            feature = by_class[cls]
            assert feature["feature_id"] == f"F{index:03d}", feature
            assert isinstance(feature.get("depends_on"), list), feature
            assert feature.get("expected_gates"), feature
            assert feature.get("evidence_refs"), feature
            handoff = feature.get("handoff_semantics") or {}
            assert handoff.get("to") == "/epic", feature
            executable = handoff.get("executable_work", "")
            assert "worker" in executable or "story_gcw" in executable, feature

        dispatch = json.loads(run(
            "dispatch-feature",
            "--package-pool-root", str(pool),
            "--goal-id", goal_id,
            "--feature-class", "creative_strategy",
            "--story-number", "222",
        ).stdout)
        assert dispatch["feature_id"] == "F002", dispatch
        assert dispatch["feature_class"] == "creative_strategy", dispatch
        assert dispatch["story_refs"] and dispatch["gcw_plan_refs"], dispatch
        manifest = read_json(manifest_path)
        feature = manifest["features"][0]
        assert feature["feature_class"] == "creative_strategy", feature
        assert feature["expected_gates"], feature
        assert feature["evidence_refs"], feature
        assert feature["handoff_semantics"]["to"] == "/epic", feature
        gcw_plan_ref = dispatch["gcw_plan_refs"][0]
        gcw_plan = read_json(pool / "goals" / goal_id / gcw_plan_ref)
        assert gcw_plan["scope_guard"]["no_feature_direct_worker"] is True, gcw_plan
        assert gcw_plan["feature_class"] == "creative_strategy", gcw_plan
        assert gcw_plan["expected_gates"], gcw_plan

        blocked = run(
            "dispatch-feature",
            "--package-pool-root", str(pool),
            "--goal-id", goal_id,
            "--direct-worker",
            allow_fail=True,
        )
        assert blocked.returncode != 0, blocked
        assert "direct-to-worker dispatch is forbidden" in (blocked.stderr + blocked.stdout), blocked.stderr + blocked.stdout

    print(json.dumps({"status": "pass", "runtime": str(RUNTIME), "classes": EXPECTED_CLASSES}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
