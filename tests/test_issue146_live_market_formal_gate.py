#!/usr/bin/env python3
"""Issue #146 regression: offline-seed creative evidence must not yield formal PASS."""

from __future__ import annotations

import argparse
import importlib.util
import json
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"


def load_gapp():
    spec = importlib.util.spec_from_file_location("gapp", GAPP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _minimal_passing_story223_gates():
    return {
        "verdict": "pass",
        "product_quality_semantic_gate": {"status": "pass"},
        "review_asset_gate": {"status": "pass"},
        "ios_lane_gate": {"status": "pass"},
        "acceptance_gate": {"status": "pass"},
        "failed_gates": [],
    }


def _minimal_passing_manifest(tmp: Path, *, live_fetch_status: str, competitor_search_status: str):
    """Build a manifest that passes all checks EXCEPT live market readback."""
    (tmp / "market_intelligence").mkdir(parents=True)
    (tmp / "creative_stage").mkdir(parents=True)
    (tmp / "evidence_pack").mkdir(parents=True)
    (tmp / "package_profile.json").write_text("{}", encoding="utf-8")
    (tmp / "prototype_manifest.json").write_text(json.dumps({
        "schema_version": "prototype-manifest.v1",
        "runtime_verified": True,
        "screen_count": 5,
        "screens": [{"screen_id": f"s{i}"} for i in range(5)],
    }), encoding="utf-8")
    return {
        "stages": {
            "market_intelligence": {
                "gate": {
                    "live_fetch_status": live_fetch_status,
                    "competitor_search_status": competitor_search_status,
                    "verdict": "ACCEPTED_RISK" if live_fetch_status != "live_fetch_passed" else "PASS",
                },
            },
            "creative_strategy": {
                "gate": {
                    "live_fetch_status": live_fetch_status,
                    "competitor_search_status": competitor_search_status,
                },
                "selected_concept": {"name": "Focus Field Pulse"},
            },
        },
        "steps": {
            "appspec": {"app_name": "Focus Field Pulse"},
        },
        "production_bundle": {
            "market_intelligence": {"path": str(tmp / "market_intelligence"), "exists": True},
            "creative_stage": {"path": str(tmp / "creative_stage"), "exists": True},
            "screen_blueprints": {"path": str(tmp / "creative_stage"), "exists": True},
            "package_profile": {"path": str(tmp / "package_profile.json"), "exists": True},
            "evidence_pack": {"path": str(tmp / "evidence_pack"), "exists": True},
            "prototype_manifest": {"path": str(tmp / "prototype_manifest.json"), "exists": True},
        },
        "artifacts": {
            "market_intelligence": str(tmp / "market_intelligence"),
            "creative_stage": str(tmp / "creative_stage"),
            "package_profile": str(tmp / "package_profile.json"),
            "evidence_pack": str(tmp / "evidence_pack"),
            "prototype_manifest": str(tmp / "prototype_manifest.json"),
        },
    }


def _make_args(*, enforce_gates: bool = True):
    args = argparse.Namespace()
    args.enforce_package_readiness_gates = enforce_gates
    return args


def test_issue146_offline_seed_blocks_formal_pass():
    """Offline seed + competitor_search_pending MUST block formal package quality PASS."""
    gapp = load_gapp()
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        manifest = _minimal_passing_manifest(
            tmp,
            live_fetch_status="offline_seed_pending_live_fetch",
            competitor_search_status="competitor_search_pending",
        )
        story223_path = tmp / "story223_package_gates.json"
        story223_path.write_text("{}", encoding="utf-8")
        verdict = gapp.build_package_quality_verdict(
            args=_make_args(),
            manifest=manifest,
            story223_gates=_minimal_passing_story223_gates(),
            story223_gate_path=story223_path,
        )
        assert verdict["verdict"] == "blocked", f"Expected blocked, got: {verdict['verdict']}"
        assert "live_market_readback" in verdict["blocked_checks"]


def test_issue146_live_market_passed_allows_formal_pass():
    """Live fetch + live search PASS should not block on market readback."""
    gapp = load_gapp()
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        manifest = _minimal_passing_manifest(
            tmp,
            live_fetch_status="live_fetch_passed",
            competitor_search_status="live_search_passed",
        )
        story223_path = tmp / "story223_package_gates.json"
        story223_path.write_text("{}", encoding="utf-8")
        verdict = gapp.build_package_quality_verdict(
            args=_make_args(),
            manifest=manifest,
            story223_gates=_minimal_passing_story223_gates(),
            story223_gate_path=story223_path,
        )
        assert "live_market_readback" not in verdict.get("blocked_checks", [])


def test_issue146_split_lineage_blocks_formal_pass():
    """Name drift from selected_concept to final app_name must block formal PASS."""
    gapp = load_gapp()
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        manifest = _minimal_passing_manifest(
            tmp,
            live_fetch_status="live_fetch_passed",
            competitor_search_status="live_search_passed",
        )
        manifest["stages"]["creative_strategy"]["selected_concept"] = {"name": "Focus Field Pulse"}
        manifest["steps"]["appspec"] = {"app_name": "今日三件事"}
        story223_path = tmp / "story223_package_gates.json"
        story223_path.write_text("{}", encoding="utf-8")
        verdict = gapp.build_package_quality_verdict(
            args=_make_args(),
            manifest=manifest,
            story223_gates=_minimal_passing_story223_gates(),
            story223_gate_path=story223_path,
        )
        assert verdict["verdict"] == "blocked", f"Expected blocked, got: {verdict['verdict']}"
        assert "lineage_consistency" in verdict["blocked_checks"]
        lineage_check = verdict["checks"]["lineage_consistency"]
        assert lineage_check["blocker_code"] == "split_lineage_name_drift"


def test_issue146_consistent_lineage_passes():
    """Matching concept/app name should not trigger lineage blocker."""
    gapp = load_gapp()
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        manifest = _minimal_passing_manifest(
            tmp,
            live_fetch_status="live_fetch_passed",
            competitor_search_status="live_search_passed",
        )
        manifest["stages"]["creative_strategy"]["selected_concept"] = {"name": "Focus Field Pulse"}
        manifest["steps"]["appspec"] = {"app_name": "Focus Field Pulse"}
        story223_path = tmp / "story223_package_gates.json"
        story223_path.write_text("{}", encoding="utf-8")
        verdict = gapp.build_package_quality_verdict(
            args=_make_args(),
            manifest=manifest,
            story223_gates=_minimal_passing_story223_gates(),
            story223_gate_path=story223_path,
        )
        assert "lineage_consistency" not in verdict.get("blocked_checks", [])


def test_issue146_default_live_fetch_enabled(monkeypatch):
    """write_market_intelligence_artifacts attempts live RSS + competitor search by default."""
    gapp = load_gapp()
    monkeypatch.delenv("GAPP_LIVE_MARKET_FETCH", raising=False)
    monkeypatch.delenv("GAPP_LIVE_COMPETITOR_SEARCH", raising=False)
    calls = {"market": 0, "competitor": 0}

    def fake_market_sources(intent: str):
        calls["market"] += 1
        return {
            "live_sources_available": True,
            "sources": [{"live_fetch_status": "live_fetch_passed", "market": "us"}],
            "samples": [{"app_name": f"Live App {i}", "market": "us", "chart_type": "newapplications", "mechanism_hint": "quick capture", "sample_id": str(i)} for i in range(120)],
            "fetched_at": "test",
        }

    def fake_competitor_validation(queries_by_idea):
        calls["competitor"] += 1
        return {
            "schema_version": "competitor-validation.v1",
            "live_search_status": "live_search_passed",
            "claim_status": "live_competitor_readback",
            "validations": [],
        }

    monkeypatch.setattr(gapp, "fetch_live_market_sources", fake_market_sources)
    monkeypatch.setattr(gapp, "fetch_live_competitor_validation", fake_competitor_validation)

    with tempfile.TemporaryDirectory() as raw:
        result_disabled = gapp.write_market_intelligence_artifacts(
            "test intent", Path(raw) / "mi_disabled",
            enable_live_fetch=False,
            enable_live_competitor_search=False,
        )
        assert result_disabled["gate"]["live_fetch_status"] == "offline_seed_pending_live_fetch"
        assert result_disabled["gate"]["competitor_search_status"] == "competitor_search_pending"
        assert calls == {"market": 0, "competitor": 0}

        result_default = gapp.write_market_intelligence_artifacts("test intent", Path(raw) / "mi_default")
        assert result_default["gate"]["live_fetch_status"] == "live_fetch_passed"
        assert result_default["gate"]["competitor_search_status"] == "live_search_passed"
        assert calls == {"market": 1, "competitor": 1}


def test_issue146_embedded_omx_blocks_without_live_market():
    """Embedded OMX verdict must BLOCK when orchestration lacks live market evidence."""
    gapp = load_gapp()
    evidence = {
        "verdict": "PASS",
        "blocked_checks": [],
        "checks": {},
        "story_count": 3,
        "story_ids": ["s1", "s2", "s3"],
        "team_run_count": 3,
        "team_story_ids": ["s1", "s2", "s3"],
        "team_covers_stories": True,
        "story_ultraqa_count": 3,
        "story_ultraqa_ids": ["s1", "s2", "s3"],
        "story_ultraqa_covers_stories": True,
        "runtime_screenshot_count": 5,
    }
    orchestration = {
        "evidence_readback": {},
        "artifact_refs": {"omx_run": "/tmp/run.json", "omx_ledger": "/tmp/ledger.jsonl"},
        "truth_boundary": "test",
    }
    classification = {"intent_type": "package_mobile_screenshot"}
    verdict = gapp.build_embedded_omx_package_quality_verdict(
        classification=classification,
        orchestration=orchestration,
        evidence=evidence,
    )
    assert verdict["verdict"] == "BLOCK"
    assert "live_market_readback_not_pass" in verdict["blocked_checks"]
    assert verdict["mobile_release_delivery_verdict"] == "BLOCK"


def test_issue146_embedded_omx_passes_with_live_market():
    """Embedded OMX verdict PASS when orchestration has live market evidence."""
    gapp = load_gapp()
    evidence = {
        "verdict": "PASS",
        "blocked_checks": [],
        "checks": {},
        "story_count": 3,
        "story_ids": ["s1", "s2", "s3"],
        "team_run_count": 3,
        "team_story_ids": ["s1", "s2", "s3"],
        "team_covers_stories": True,
        "story_ultraqa_count": 3,
        "story_ultraqa_ids": ["s1", "s2", "s3"],
        "story_ultraqa_covers_stories": True,
        "runtime_screenshot_count": 5,
    }
    orchestration = {
        "evidence_readback": {
            "market_intelligence_gate": {
                "live_fetch_status": "live_fetch_passed",
                "competitor_search_status": "live_search_passed",
            },
        },
        "artifact_refs": {"omx_run": "/tmp/run.json", "omx_ledger": "/tmp/ledger.jsonl"},
        "truth_boundary": "test",
    }
    classification = {"intent_type": "package_mobile_screenshot"}
    verdict = gapp.build_embedded_omx_package_quality_verdict(
        classification=classification,
        orchestration=orchestration,
        evidence=evidence,
    )
    assert verdict["verdict"] == "PASS"
    assert verdict["mobile_release_delivery_verdict"] == "PASS"
    assert verdict["live_market_gate"]["passed"] is True
