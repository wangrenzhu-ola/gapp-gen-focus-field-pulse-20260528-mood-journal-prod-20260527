#!/usr/bin/env python3
"""Issue #61 regression tests for mandatory Market Intelligence + Creative Stage."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"
RUNTIME = REPO_ROOT / "skills" / "gapp" / "references" / "goal_mode_runtime.py"


def load_gapp_module():
    spec = importlib.util.spec_from_file_location("gapp", GAPP_PATH)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_issue_61_creative_stage_writes_required_artifacts():
    module = load_gapp_module()
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        market = module.write_market_intelligence_artifacts("field operator checklist", root / "market_intelligence")
        creative = module.write_creative_stage_artifacts("field operator checklist", root / "creative_stage", market)

        required_market = [
            "market_sources_manifest",
            "hot_app_samples",
            "sample_selection",
            "trend_signal_report",
            "market_gap_map",
            "competitor_validation",
            "theme_name_history",
            "market_intelligence_gate_report",
        ]
        required_creative = [
            "creative_brief",
            "idea_variants",
            "selected_concept",
            "mobile_ui_style_guide",
            "screen_blueprints",
            "creative_gate_report",
        ]
        assert set(required_market).issubset(market["artifacts"])
        assert set(required_creative).issubset(creative["artifacts"])
        assert market["gate"]["verdict"] in {"PASS", "ACCEPTED_RISK"}
        assert market["gate"]["checks"]["selected_sample_count"] == 120
        assert market["gate"]["checks"]["first_40_scan_count"] == 40
        assert market["gate"]["checks"]["clustered_remaining_sample_count"] == 80
        assert market["gate"]["checks"]["trend_signal_count"] >= 3
        assert creative["gate"]["verdict"] in {"PASS", "ACCEPTED_RISK"}
        assert creative["gate"]["checks"]["idea_variant_count"] >= 3
        assert creative["gate"]["checks"]["screen_blueprint_count"] >= 4

        variants_path = Path(creative["artifacts"]["idea_variants"]["path"])
        variants = json.loads(variants_path.read_text(encoding="utf-8"))["variants"]
        assert len(variants) >= 3
        assert all(item["non_repeat_reason"] for item in variants)

        sample_selection_path = Path(market["artifacts"]["sample_selection"]["path"])
        sample_selection = json.loads(sample_selection_path.read_text(encoding="utf-8"))
        assert len(sample_selection["selected_samples"]) == 120
        assert len(sample_selection["first_40_scan"]) == 40
        assert sum(cluster["sample_count"] for cluster in sample_selection["clustered_remaining_80"]) == 80
        assert all(item["transformation_note"] for item in sample_selection["first_40_scan"])


def run_runtime(*args: str) -> dict:
    result = subprocess.run([sys.executable, str(RUNTIME), *args], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr + result.stdout
    return json.loads(result.stdout)


def test_issue_61_goal_taxonomy_has_market_and_creative_before_product():
    with tempfile.TemporaryDirectory() as raw:
        pool = Path(raw) / "package-pool"
        created = run_runtime("init", "--package-pool-root", str(pool), "--goal-id", "GLG-ISSUE-61", "--app-name", "Issue 61")
        goal_id = created["goal_id"]
        run_runtime("plan", "--package-pool-root", str(pool), "--goal-id", goal_id)
        manifest = json.loads((pool / "goals" / goal_id / "manifest.json").read_text(encoding="utf-8"))
        classes = manifest["feature_taxonomy"]["ordered_feature_classes"]
        assert classes[:3] == ["market_intelligence", "creative_strategy", "product_functionality"]
        assert "topic_strategy" not in classes
        assert manifest["artifact_evidence"]["market_intelligence"] == []
        assert manifest["artifact_evidence"]["creative"] == []

        dispatch = run_runtime(
            "dispatch-feature",
            "--package-pool-root",
            str(pool),
            "--goal-id",
            goal_id,
            "--feature-class",
            "creative_strategy",
            "--story-number",
            "61",
        )
        assert dispatch["feature_id"] == "F002"
        assert dispatch["feature_class"] == "creative_strategy"
        assert "creative_stage/idea_variants.json" in dispatch["evidence_refs"]


if __name__ == "__main__":
    test_issue_61_creative_stage_writes_required_artifacts()
    test_issue_61_goal_taxonomy_has_market_and_creative_before_product()
    print("PASS: issue 61 creative stage tests")
