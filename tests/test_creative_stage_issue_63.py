#!/usr/bin/env python3
"""Issue #63 regression tests for Market Intelligence and Creative Stage gates."""

from __future__ import annotations

import importlib.util
import json
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"
RUNTIME = REPO_ROOT / "skills" / "gapp" / "references" / "goal_mode_runtime.py"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_issue_63_goal_mode_market_refs_include_history_dedupe():
    runtime = load_module(RUNTIME, "goal_mode_runtime")
    market = runtime.default_feature_for(feature_class="market_intelligence")
    creative = runtime.default_feature_for(feature_class="creative_strategy")

    assert market is not None
    assert creative is not None
    assert "market_intelligence/theme_name_history.jsonl" in market["evidence_refs"]
    assert "creative_stage/creative_gate_report.json" in creative["evidence_refs"]


def test_issue_63_gate_blocks_clone_crud_synonym_structure_and_history_repeat():
    gapp = load_module(GAPP_PATH, "gapp_issue_63")
    result = gapp.evaluate_market_creative_gate(
        samples=[{"app_name": "Copied App"}] * 126,
        selected=[{"app_name": "Copied App"}] * 120,
        first_40_scan=[{"app_name": "Copied App"}] * 40,
        clustered_remaining_80=[{"sample_count": 80}],
        signals=[{"sample_evidence": ["Copied App"]}],
        variants=[{"idea_id": "idea-1"}] * 3,
        selected_concept={"idea_id": "idea-1"},
        screens=[{"screen_id": str(i)} for i in range(4)],
        live_sources_available=True,
        competitor_search_available=True,
        historical_repeat_detected=True,
        clone_risk_detected=True,
        crud_reskin_detected=True,
        synonym_migration_detected=True,
        unchanged_screen_structure_detected=True,
    )

    assert result["verdict"] == "BLOCK"
    codes = {item["code"] for item in result["blockers"]}
    assert {
        "popular_app_copy",
        "crud_reskin",
        "synonym_topic_migration",
        "unchanged_screen_structure",
        "theme_name_history_repeat",
    }.issubset(codes)


def test_issue_63_gate_accepts_risk_for_offline_source_and_competitor_fallbacks():
    gapp = load_module(GAPP_PATH, "gapp_issue_63_risk")
    result = gapp.evaluate_market_creative_gate(
        samples=[{"app_name": "Seed App"}] * 126,
        selected=[{"app_name": "Seed App"}] * 120,
        first_40_scan=[{"app_name": "Seed App"}] * 40,
        clustered_remaining_80=[{"sample_count": 80}],
        signals=[{"sample_evidence": ["Seed App"]}],
        variants=[{"idea_id": "idea-1"}] * 3,
        selected_concept={"idea_id": "idea-1"},
        screens=[{"screen_id": str(i)} for i in range(4)],
        live_sources_available=False,
        competitor_search_available=False,
    )

    assert result["verdict"] == "ACCEPTED_RISK"
    codes = {item["code"] for item in result["accepted_risks"]}
    assert {"offline_seed_pending_live_fetch", "competitor_search_pending"} == codes
    assert not result["blockers"]
    assert result["checks"]["first_40_scan_count"] == 40
    assert result["checks"]["clustered_remaining_sample_count"] == 80


def test_issue_63_artifacts_and_failure_readback_keep_early_stage_refs():
    gapp = load_module(GAPP_PATH, "gapp_issue_63_artifacts")
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        market = gapp.write_market_intelligence_artifacts("field operator checklist", root / "market_intelligence")
        creative = gapp.write_creative_stage_artifacts("field operator checklist", root / "creative_stage", market)

        required_market = {
            "market_sources_manifest",
            "hot_app_samples",
            "sample_selection",
            "trend_signal_report",
            "market_gap_map",
            "competitor_validation",
            "theme_name_history",
            "market_intelligence_gate_report",
        }
        required_creative = {
            "creative_brief",
            "idea_variants",
            "selected_concept",
            "mobile_ui_style_guide",
            "screen_blueprints",
            "creative_gate_report",
        }
        assert required_market.issubset(market["artifacts"])
        assert required_creative.issubset(creative["artifacts"])
        assert market["gate"]["verdict"] == "ACCEPTED_RISK"
        assert creative["gate"]["verdict"] == "ACCEPTED_RISK"

        history_ref = market["artifacts"]["theme_name_history"]
        assert Path(history_ref["path"]).exists()
        sample_selection_path = Path(market["artifacts"]["sample_selection"]["path"])
        sample_selection = json.loads(sample_selection_path.read_text(encoding="utf-8"))
        assert len(sample_selection["first_40_scan"]) == 40
        assert sum(cluster["sample_count"] for cluster in sample_selection["clustered_remaining_80"]) == 80
        gate_path = Path(market["artifacts"]["market_intelligence_gate_report"]["path"])
        assert json.loads(gate_path.read_text(encoding="utf-8"))["accepted_risks"]


def test_issue_63_failure_production_bundle_keeps_early_stage_refs():
    gapp = load_module(GAPP_PATH, "gapp_issue_63_failure_bundle")
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        paths = {
            "market_intelligence": root / "market_intelligence",
            "creative_stage": root / "creative_stage",
        }
        market = gapp.write_market_intelligence_artifacts("field operator checklist", paths["market_intelligence"])
        gapp.write_creative_stage_artifacts("field operator checklist", paths["creative_stage"], market)
        manifest = {"production_bundle": {"product_report": {"path": str(root / "product_report.md")}}}

        gapp.mirror_early_stage_refs_to_production_bundle(manifest, paths)

        bundle = manifest["production_bundle"]
        for key in [
            "market_intelligence",
            "creative_stage",
            "creative_brief",
            "idea_variants",
            "selected_concept",
            "mobile_ui_style_guide",
            "screen_blueprints",
        ]:
            assert bundle[key]["exists"] is True
        assert manifest["artifact_refs"] is bundle


if __name__ == "__main__":
    test_issue_63_goal_mode_market_refs_include_history_dedupe()
    test_issue_63_gate_blocks_clone_crud_synonym_structure_and_history_repeat()
    test_issue_63_gate_accepts_risk_for_offline_source_and_competitor_fallbacks()
    test_issue_63_artifacts_and_failure_readback_keep_early_stage_refs()
    test_issue_63_failure_production_bundle_keeps_early_stage_refs()
    print("PASS: issue 63 creative stage tests")
