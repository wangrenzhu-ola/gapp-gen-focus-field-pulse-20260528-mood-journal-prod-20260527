#!/usr/bin/env python3
"""Issue #68 regressions for truthful A-package closeout readback."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"
COMPILE_PATH = REPO_ROOT / "skills" / "flutter-appspec-compiler" / "compile.py"
REVIEW_ASSETS_PATH = REPO_ROOT / "skills" / "flutter-review-assets" / "generate_assets.py"


def load_gapp():
    spec = importlib.util.spec_from_file_location("gapp_issue_68", GAPP_PATH)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def load_module(name: str, path: Path):
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module
    finally:
        try:
            sys.path.remove(str(path.parent))
        except ValueError:
            pass


def test_issue_68_offline_market_and_competitor_artifacts_do_not_claim_live_readback():
    gapp = load_gapp()
    setattr(gapp, "fetch_live_market_sources", lambda intent: {"live_sources_available": False, "sources": [], "samples": [], "fetched_at": "2026-05-22T00:00:00Z"})
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        market = gapp.write_market_intelligence_artifacts("field operator checklist", root / "market_intelligence")

        sources = json.loads(Path(market["artifacts"]["market_sources_manifest"]["path"]).read_text(encoding="utf-8"))
        competitor = json.loads(Path(market["artifacts"]["competitor_validation"]["path"]).read_text(encoding="utf-8"))
        gate = json.loads(Path(market["artifacts"]["market_intelligence_gate_report"]["path"]).read_text(encoding="utf-8"))

        assert sources["live_fetch_status"] == "offline_seed_pending_live_fetch"
        assert sources["claim_status"] == "partial_not_live_readback"
        assert {item["claim_status"] for item in sources["sources"]} == {"partial_not_live_readback"}
        assert competitor["live_search_status"] == "competitor_search_pending"
        assert competitor["claim_status"] == "partial_not_live_competitor_readback"
        assert gate["claim_status"] == "partial_not_full_a_package_evidence"
        assert gate["live_fetch_status"] == "offline_seed_pending_live_fetch"
        assert gate["competitor_search_status"] == "competitor_search_pending"


def test_issue_68_failure_readback_pins_downstream_compliance_owner_not_creative_failure():
    gapp = load_gapp()
    manifest = {
        "status": "fail",
        "artifacts": {"market_intelligence": {"path": "market"}, "creative_strategy": {"path": "creative"}},
        "stages": {
            "market_intelligence": {
                "status": "accepted_risk",
                "gate": {"accepted_risks": [{"code": "offline_seed_pending_live_fetch"}]},
            },
            "creative_strategy": {
                "status": "accepted_risk",
                "gate": {"accepted_risks": [{"code": "competitor_search_pending"}]},
            },
            "compliance_gate": {
                "status": "failed",
                "blocker_code": "compliance_gate_failed",
                "blocker_reason": "Review asset compliance checks did not all pass.",
            },
        },
    }

    readback = gapp.build_failure_readback(manifest, owner_stage="compliance_gate")

    assert readback["owner_stage"] == "compliance_gate"
    assert readback["blocker_code"] == "compliance_gate_failed"
    assert readback["market_intelligence_status"] == "accepted_risk"
    assert readback["creative_strategy_status"] == "accepted_risk"
    assert readback["early_stage_refs_preserved"] is True
    assert readback["full_a_package_claim_allowed"] is False
    assert readback["accepted_risk_codes"] == ["competitor_search_pending", "offline_seed_pending_live_fetch"]


def test_issue_68_live_market_readback_removes_offline_seed_risk_but_keeps_competitor_pending():
    gapp = load_gapp()
    samples = [
        {
            "sample_id": f"live-{idx:03d}",
            "app_name": f"Live App {idx}",
            "market": "gb",
            "chart_type": "newapplications",
            "rank": idx,
            "source_url": "https://itunes.apple.com/gb/rss/newapplications/limit=50/xml",
            "mechanism_hint": ["quick capture", "progress loop", "guided checklist", "visual dashboard"][idx % 4],
            "evidence_mode": "live_rss_readback",
        }
        for idx in range(1, 127)
    ]
    live_sources = [{
        "source_id": "app_store_gb_new",
        "url": "https://itunes.apple.com/gb/rss/newapplications/limit=50/xml",
        "market": "gb",
        "chart_type": "newapplications",
        "fetched_at": "2026-05-22T00:00:00Z",
        "http_status": 200,
        "sample_count": 126,
        "sha256": "abc",
        "collection_mode": "live_rss_readback",
        "live_fetch_status": "live_fetch_passed",
        "claim_status": "live_readback",
    }]
    setattr(gapp, "fetch_live_market_sources", lambda intent: {"live_sources_available": True, "sources": live_sources, "samples": samples, "fetched_at": "2026-05-22T00:00:00Z"})
    with tempfile.TemporaryDirectory() as raw:
        market = gapp.write_market_intelligence_artifacts("field operator checklist", Path(raw) / "market_intelligence", enable_live_fetch=True)
        sources = json.loads(Path(market["artifacts"]["market_sources_manifest"]["path"]).read_text(encoding="utf-8"))
        gate = json.loads(Path(market["artifacts"]["market_intelligence_gate_report"]["path"]).read_text(encoding="utf-8"))

    assert sources["live_fetch_status"] == "live_fetch_passed"
    assert sources["claim_status"] == "live_readback"
    assert gate["live_fetch_status"] == "live_fetch_passed"
    assert gate["claim_status"] == "partial_pending_competitor_search"
    assert {item["code"] for item in gate["accepted_risks"]} == {"competitor_search_pending"}


def test_issue_68_live_competitor_readback_removes_competitor_pending_when_enabled():
    gapp = load_gapp()
    live_sources = [{
        "source_id": "app_store_gb_new",
        "url": "https://itunes.apple.com/gb/rss/newapplications/limit=50/xml",
        "market": "gb",
        "chart_type": "newapplications",
        "fetched_at": "2026-05-22T00:00:00Z",
        "http_status": 200,
        "sample_count": 126,
        "sha256": "abc",
        "collection_mode": "live_rss_readback",
        "live_fetch_status": "live_fetch_passed",
        "claim_status": "live_readback",
    }]
    samples = [
        {
            "sample_id": f"live-{idx:03d}",
            "app_name": f"Live App {idx}",
            "market": "gb",
            "chart_type": "newapplications",
            "rank": idx,
            "source_url": live_sources[0]["url"],
            "mechanism_hint": ["quick capture", "progress loop", "guided checklist", "visual dashboard"][idx % 4],
        }
        for idx in range(1, 127)
    ]
    competitor = {
        "schema_version": "competitor-validation.v1",
        "search_policy": {"mode": "live_itunes_search_readback"},
        "live_search_status": "live_search_passed",
        "claim_status": "live_competitor_readback",
        "validations": [{"idea_id": "idea-1", "status": "live_readback", "query_results": [{"live_search_status": "live_search_passed"}]}],
    }
    setattr(gapp, "fetch_live_market_sources", lambda intent: {"live_sources_available": True, "sources": live_sources, "samples": samples, "fetched_at": "2026-05-22T00:00:00Z"})
    setattr(gapp, "fetch_live_competitor_validation", lambda queries: competitor)
    with tempfile.TemporaryDirectory() as raw:
        market = gapp.write_market_intelligence_artifacts(
            "field operator checklist",
            Path(raw) / "market_intelligence",
            enable_live_fetch=True,
            enable_live_competitor_search=True,
        )
        competitor_doc = json.loads(Path(market["artifacts"]["competitor_validation"]["path"]).read_text(encoding="utf-8"))
        gate = json.loads(Path(market["artifacts"]["market_intelligence_gate_report"]["path"]).read_text(encoding="utf-8"))

    assert competitor_doc["live_search_status"] == "live_search_passed"
    assert competitor_doc["claim_status"] == "live_competitor_readback"
    assert gate["competitor_search_status"] == "live_search_passed"
    assert gate["claim_status"] == "live_market_and_competitor_readback"
    assert "competitor_search_pending" not in {item["code"] for item in gate["accepted_risks"]}


def test_issue_68_zero_result_competitor_live_search_stays_pending(monkeypatch):
    gapp = load_gapp()

    class EmptySearchResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return b'{"resultCount":0,"results":[]}'

    monkeypatch.setattr(gapp.urllib.request, "urlopen", lambda url, timeout: EmptySearchResponse())

    result = gapp.fetch_live_competitor_validation({
        "idea-1": ["zzzzzzzz no app should match"],
        "idea-2": ["qqqqqqqq no app should match"],
    })

    assert result["live_search_status"] == "competitor_search_pending"
    assert result["claim_status"] == "partial_not_live_competitor_readback"
    assert {item["status"] for item in result["validations"]} == {"accepted_risk"}
    assert {qr["live_search_status"] for item in result["validations"] for qr in item["query_results"]} == {"live_search_empty"}


def test_issue_68_creative_gate_inherits_live_market_and_competitor_status(tmp_path):
    gapp = load_gapp()
    market_summary = {
        "output_dir": str(tmp_path / "market_intelligence"),
        "gate": {
            "verdict": "PASS",
            "live_fetch_status": "live_fetch_passed",
            "competitor_search_status": "live_search_passed",
            "claim_status": "live_market_and_competitor_readback",
            "checks": {
                "app_store_sample_count": 126,
                "selected_sample_count": 120,
                "first_40_scan_count": 40,
                "clustered_remaining_sample_count": 80,
                "trend_signal_count": 3,
            },
            "accepted_risks": [],
        },
    }

    creative = gapp.write_creative_stage_artifacts("field operator checklist", tmp_path / "creative_stage", market_summary)
    gate = json.loads(Path(creative["artifacts"]["creative_gate_report"]["path"]).read_text(encoding="utf-8"))

    assert gate["verdict"] == "PASS"
    assert gate["accepted_risks"] == []
    assert gate["live_fetch_status"] == "live_fetch_passed"
    assert gate["competitor_search_status"] == "live_search_passed"
    assert gate["claim_status"] == "live_market_and_competitor_readback"


def test_issue_68_real_asset_file_manifest_refs_survive_downstream_failure(tmp_path):
    gapp = load_gapp()
    review_assets = tmp_path / "review_assets"
    review_assets.mkdir()
    asset_manifest = review_assets / "asset_file_manifest.json"
    metadata = review_assets / "metadata_bundle.json"
    material = review_assets / "material_pack_precheck.json"
    consistency = review_assets / "consistency_risks.json"
    screenshots = review_assets / "screenshots"
    screenshots.mkdir()

    def write_asset(rel_path: str, role: str, source: str, width: int, height: int) -> dict:
        file_path = review_assets / rel_path
        _write_test_png(file_path, width, height)
        content = file_path.read_bytes()
        return {
            "path": rel_path,
            "sha256": hashlib.sha256(content).hexdigest(),
            "size": len(content),
            "dimensions": {"width": width, "height": height},
            "source": source,
            "role": role,
        }

    asset_manifest.write_text(json.dumps({
        "schema_version": "asset-file-manifest.v1",
        "verdict": "ready",
        "assets": [
            *[write_asset(f"screenshots/{idx:02d}.png", "runtime_store_screenshot", "runtime_capture", 390, 844) for idx in range(1, 5)],
            write_asset("launch.png", "launch_image", "provided_launch_image", 1024, 1024),
            write_asset("mipmap/ic_launcher.png", "icon", "generated_flutter_project", 1024, 1024),
        ],
        "counts": {"icon": 1, "launch_image": 1, "runtime_store_screenshot": 4},
        "blockers": [],
    }), encoding="utf-8")
    metadata.write_text(json.dumps({"verdict": "ready", "rows": [
        {"field": "privacy_policy_url", "reviewer_status": "ready"},
        {"field": "user_agreement_url", "reviewer_status": "ready"},
        {"field": "support_url", "reviewer_status": "ready"},
    ], "blockers": []}), encoding="utf-8")
    material.write_text(json.dumps({"verdict": "ready", "items": [{"item": "screenshots", "required": True, "status": "present"}], "blockers": []}), encoding="utf-8")
    consistency.write_text(json.dumps({"verdict": "clear", "risks": []}), encoding="utf-8")

    paths = {"review_assets": review_assets}
    manifest = {"artifacts": {}, "production_bundle": {}}
    gapp.attach_review_asset_artifacts(manifest, paths)
    gate = gapp._review_asset_gate(manifest)

    assert manifest["artifacts"]["asset_file_manifest"] == str(asset_manifest)
    assert manifest["production_bundle"]["asset_file_manifest"]["exists"] is True
    assert manifest["production_bundle"]["screenshots"]["artifact_type"] == "directory"
    assert gate["status"] == "pass"
    assert gate["blockers"] == []


def test_issue_68_product_quality_gate_blocks_demo_timer_template():
    gapp = load_gapp()
    appspec = {
        "name": "a_simple_daily_focus_timer_app",
        "app": {"display_name": "A simple daily focus timer app", "template": "timer_tracker"},
        "user_value": "A simple daily focus timer app",
        "pages": [{"id": "home", "title": "A simple daily focus timer app"}],
        "flows": [{"id": "main_flow", "steps": ["open_home", "interact", "see_result"]}],
        "visual": {"style": "modern"},
        "domain": {"entities": [{"name": "Task"}]},
    }

    gate = gapp.evaluate_product_quality_semantic_gate(appspec)

    assert gate["verdict"] == "blocked"
    codes = {item["code"] for item in gate["blockers"]}
    assert "low_entropy_prompt_derived_name" in codes
    assert "insufficient_product_depth_pages" in codes
    assert "insufficient_product_depth_flows" in codes
    assert "demo_template_not_productized" in codes


def test_issue_68_product_quality_gate_passes_productized_package_profile():
    gapp = load_gapp()
    appspec = {
        "name": "snagpad",
        "app": {"display_name": "SnagPad", "template": "list_detail"},
        "user_value": "Track property snags and defects during home inspections",
        "pages": [
            {"id": "home", "title": "Dashboard"},
            {"id": "snag_list", "title": "Snag List"},
            {"id": "settings", "title": "Settings"},
        ],
        "flows": [{"id": "main_flow", "steps": ["open_home", "view_dashboard", "browse_snags", "view_snag_detail"]}],
        "visual": {"style": "modern"},
        "domain": {"entities": [{"name": "Snag"}]},
    }
    feature_inventory = {"features": [{"id": "f1"}, {"id": "f2"}, {"id": "f3"}]}

    gate = gapp.evaluate_product_quality_semantic_gate(appspec, feature_inventory=feature_inventory)

    assert gate["verdict"] == "pass"
    assert gate["blockers"] == []
    assert gate["checks"]["product_tier_ready"] is True


def test_issue_68_product_quality_gate_blocks_split_shallow_flows():
    gapp = load_gapp()
    appspec = {
        "name": "routecraft",
        "app": {"display_name": "RouteCraft", "template": "list_detail"},
        "user_value": "Plan field inspection routes",
        "pages": [{"id": "home"}, {"id": "routes"}],
        "flows": [
            {"id": "route_setup", "steps": ["open_home", "choose_route"]},
            {"id": "route_review", "steps": ["open_review", "save_route"]},
        ],
        "visual": {"style": "modern"},
        "domain": {"entities": [{"name": "Route"}]},
    }

    gate = gapp.evaluate_product_quality_semantic_gate(appspec)

    assert gate["verdict"] == "blocked"
    assert "insufficient_product_depth_flows" in {item["code"] for item in gate["blockers"]}
    assert gate["checks"]["max_flow_step_count"] == 2


def test_issue_68_product_quality_gate_blocks_padded_demo_template_without_feature_evidence():
    gapp = load_gapp()
    appspec = {
        "name": "focuscraft",
        "app": {"display_name": "FocusCraft", "template": "timer_tracker"},
        "user_value": "Coordinate focus rituals for study cohorts",
        "pages": [{"id": "home"}, {"id": "sessions"}, {"id": "insights"}],
        "flows": [{"id": "main_flow", "steps": ["open_home", "choose_ritual", "start_session", "review_insights"]}],
        "visual": {"style": "modern"},
        "domain": {"entities": [{"name": "Session"}]},
    }

    gate = gapp.evaluate_product_quality_semantic_gate(appspec)

    assert gate["verdict"] == "blocked"
    assert "demo_template_not_productized" in {item["code"] for item in gate["blockers"]}


def test_issue_68_product_quality_gate_blocks_generic_token_creative_mismatch():
    gapp = load_gapp()
    appspec = {
        "name": "dog_action_cards",
        "app": {"display_name": "Dog Action Cards", "template": "list_detail"},
        "user_value": "Track dog training routines",
        "pages": [{"id": "home"}, {"id": "cards"}],
        "flows": [{"id": "main_flow", "steps": ["open_home", "pick_card", "log_result", "review_progress"]}],
        "visual": {"style": "modern"},
        "domain": {"entities": [{"name": "TrainingCard"}]},
    }
    manifest = {"stages": {"creative_strategy": {"selected_concept": {"name": "Budget Action Cards"}}}}

    gate = gapp.evaluate_product_quality_semantic_gate(appspec, manifest=manifest)

    assert gate["verdict"] == "blocked"
    assert "creative_concept_not_reflected" in {item["code"] for item in gate["blockers"]}


def test_issue_68_story223_gates_include_product_quality_semantic_gate(tmp_path):
    gapp = load_gapp()
    appspec_path = tmp_path / "appspec.yaml"
    feature_path = tmp_path / "feature_inventory.json"
    appspec_path.write_text("""
version: 1
name: a_simple_daily_focus_timer_app
app:
  display_name: A simple daily focus timer app
  template: timer_tracker
user_value: A simple daily focus timer app
pages:
- id: home
  title: A simple daily focus timer app
flows:
- id: main_flow
  steps: [open_home, interact, see_result]
""".strip(), encoding="utf-8")
    feature_path.write_text(json.dumps({"features": [{"id": "timer"}]}), encoding="utf-8")
    manifest = {
        "platform": "android",
        "artifacts": {"appspec": str(appspec_path), "feature_inventory": str(feature_path)},
        "production_bundle": {},
        "steps": {"acceptance": {"verdict": "pass"}},
    }

    gates = gapp.evaluate_story223_package_gates(SimpleNamespace(platform="android"), manifest)

    assert "product_quality_semantic_gate" in gates
    assert gates["product_quality_semantic_gate"]["status"] == "blocked"
    assert "product_quality_semantic_gate" in gates["failed_gates"]


def _write_test_png(path: Path, width: int = 390, height: int = 844) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Minimal PNG-like bytes with a readable IHDR header; review-assets only needs dimensions/hash/size.
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + (13).to_bytes(4, "big")
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x02\x00\x00\x00"
        + b"\x00\x00\x00\x00"
    )


def _write_ready_story223_review_refs(tmp_path: Path) -> dict[str, str]:
    metadata = tmp_path / "metadata_bundle.json"
    material = tmp_path / "material_pack_precheck.json"
    consistency = tmp_path / "consistency_risks.json"
    asset_manifest = tmp_path / "asset_file_manifest.json"
    metadata.write_text(json.dumps({
        "verdict": "ready",
        "rows": [
            {"field": "privacy_policy_url", "reviewer_status": "ready"},
            {"field": "user_agreement_url", "reviewer_status": "ready"},
            {"field": "support_url", "reviewer_status": "ready"},
            {"field": "matched_kb_refs", "evidence_status": "not_applicable"},
        ],
        "blockers": [],
    }), encoding="utf-8")
    material.write_text(json.dumps({
        "verdict": "ready",
        "items": [{"item": "screenshots", "required": True, "status": "present", "evidence_ref": "screenshots/runtime_1.png"}],
        "blockers": [],
    }), encoding="utf-8")
    consistency.write_text(json.dumps({"verdict": "clear", "risks": []}), encoding="utf-8")
    def write_asset(rel_path: str, role: str, source: str, width: int = 390, height: int = 844) -> dict:
        file_path = tmp_path / rel_path
        _write_test_png(file_path, width, height)
        content = file_path.read_bytes()
        return {
            "path": rel_path,
            "sha256": hashlib.sha256(content).hexdigest(),
            "size": len(content),
            "dimensions": {"width": width, "height": height},
            "source": source,
            "role": role,
        }

    asset_manifest.write_text(json.dumps({
        "verdict": "ready",
        "counts": {"icon": 1, "launch_image": 1, "runtime_store_screenshot": 4},
        "files": [],
        "assets": [
            write_asset("icon.png", "icon", "generated_flutter_project", 1024, 1024),
            write_asset("launch.png", "launch_image", "generated_flutter_project", 1024, 1024),
            *[write_asset(f"screenshots/runtime_{idx}.png", "runtime_store_screenshot", "runtime_capture") for idx in range(1, 5)],
        ],
    }), encoding="utf-8")
    return {
        "metadata_bundle": str(metadata),
        "material_pack_precheck": str(material),
        "consistency_risks": str(consistency),
        "asset_file_manifest": str(asset_manifest),
    }


def test_issue_68_compiler_emits_productized_list_detail_depth_for_package_profile():
    compile_mod = load_module("compile_issue_68", COMPILE_PATH)
    gapp = load_gapp()

    appspec = compile_mod.compile_appspec(
        "SnagPad, a property inspection snag list for apartment handover with room defects, severity sorting, checklist, and progress dashboard"
    )
    safety = compile_mod.run_safety_preflight(appspec["user_value"], appspec)["safety_review"]
    gate = gapp.evaluate_product_quality_semantic_gate(
        appspec,
        feature_inventory={"features": [{"id": "dashboard"}, {"id": "items"}, {"id": "settings"}]},
    )

    assert appspec["app"]["display_name"] == "SnagPad"
    assert appspec["app"]["template"] == "list_detail"
    assert appspec["domain"]["entities"][0]["name"] == "Snag"
    assert "Kitchen cabinet hinge" in json.dumps(appspec["domain"], ensure_ascii=False)
    assert len(appspec["pages"]) >= 3
    assert max(len(flow["steps"]) for flow in appspec["flows"]) >= 4
    assert safety["risk_level"] in {"low", "unclassified"}
    assert "business_payment" not in safety["risk_categories"]
    assert gate["verdict"] == "pass"
    assert gate["blockers"] == []


def test_issue_68_ready_review_assets_when_legal_urls_real_assets_and_no_kb_refs(tmp_path):
    compile_mod = load_module("compile_issue_68_ready", COMPILE_PATH)
    review_mod = load_module("review_assets_issue_68", REVIEW_ASSETS_PATH)
    appspec = compile_mod.compile_appspec(
        "SnagPad, a property inspection snag list for apartment handover with room defects, severity sorting, checklist, and progress dashboard"
    )
    appspec["app"]["platforms"] = ["ios"]
    appspec["store_metadata"].update({
        "privacy_policy_url": "https://github.com/wangrenzhu-ola/automated-flutter-app-generator/blob/main/docs/generated-legal/snagpad/privacy-policy.md",
        "user_agreement_url": "https://github.com/wangrenzhu-ola/automated-flutter-app-generator/blob/main/docs/generated-legal/snagpad/user-agreement.md",
        "support_url": "https://github.com/wangrenzhu-ola/automated-flutter-app-generator/blob/main/docs/generated-legal/snagpad/support.md",
        "domain_h5_url": "https://github.com/wangrenzhu-ola/automated-flutter-app-generator/tree/main/docs/generated-legal/snagpad",
    })
    appspec["safety_review"] = {
        "matched_kb_refs": [],
        "kb_source_readback": {"status": "not_applicable_no_matched_refs"},
    }

    project = tmp_path / "project"
    (project / "lib").mkdir(parents=True)
    (project / "lib" / "main.dart").write_text("SnagPad\nListView\n", encoding="utf-8")
    _write_test_png(project / "ios" / "Runner" / "Assets.xcassets" / "AppIcon.appiconset" / "Icon-App-1024x1024@1x.png", 1024, 1024)
    _write_test_png(project / "ios" / "Runner" / "Assets.xcassets" / "LaunchImage.imageset" / "LaunchImage.png", 1024, 1024)
    screenshots = tmp_path / "screenshots"
    for idx in range(4):
        _write_test_png(screenshots / f"runtime_{idx + 1}.png", 390, 844)

    info = review_mod.extract_app_info(appspec)
    info = review_mod.attach_project_evidence(info, str(project))
    info = review_mod.attach_screenshot_evidence(info, str(screenshots))
    info = review_mod.attach_launch_image_evidence(info, None)
    asset_file_manifest = review_mod.generate_asset_file_manifest(info, str(tmp_path / "pack"))
    info["asset_file_manifest"] = asset_file_manifest
    metadata = review_mod.generate_metadata_bundle(info)
    precheck = review_mod.generate_material_pack_precheck(info)
    risks = review_mod.generate_consistency_risks(info)

    assert asset_file_manifest["verdict"] == "ready"
    assert asset_file_manifest["counts"]["icon"] >= 1
    assert asset_file_manifest["counts"]["launch_image"] >= 1
    assert asset_file_manifest["counts"]["runtime_store_screenshot"] == 4
    assert metadata["verdict"] == "ready", metadata["blockers"]
    assert precheck["verdict"] == "ready", precheck["blockers"]
    assert risks["verdict"] == "clear", risks["risks"]
    rows = {row["field"]: row for row in metadata["rows"]}
    assert rows["matched_kb_refs"]["evidence_status"] == "not_applicable"
    assert rows["privacy_policy_url"]["reviewer_status"] == "ready"


def test_issue_68_story223_blocks_missing_review_asset_evidence_even_when_product_and_ios_pass(tmp_path):
    gapp = load_gapp()
    appspec_path = tmp_path / "appspec.json"
    feature_path = tmp_path / "feature_inventory.json"
    appspec_path.write_text(json.dumps({
        "version": 1,
        "name": "snagpad",
        "app": {"display_name": "SnagPad", "template": "list_detail"},
        "user_value": "Track apartment handover defects",
        "pages": [{"id": "dashboard"}, {"id": "items"}, {"id": "settings"}],
        "flows": [{"id": "main_flow", "steps": ["open_dashboard", "review_kpis", "open_items", "inspect_detail"]}],
        "visual": {"style": "modern"},
        "domain": {"entities": [{"name": "Snag"}]},
    }), encoding="utf-8")
    feature_path.write_text(json.dumps({"features": [{"id": "dashboard"}, {"id": "items"}, {"id": "settings"}]}), encoding="utf-8")
    manifest = {
        "platform": "ios",
        "artifacts": {"appspec": str(appspec_path), "feature_inventory": str(feature_path)},
        "production_bundle": {},
        "steps": {"ios_acceptance": {"verdict": "pass", "runtime_startup_pass": True}},
    }

    gates = gapp.evaluate_story223_package_gates(SimpleNamespace(platform="ios"), manifest)

    assert gates["review_asset_gate"]["status"] == "blocked"
    assert "metadata_bundle:missing" in gates["review_asset_gate"]["blockers"]
    assert "asset_file_manifest:missing" in gates["review_asset_gate"]["blockers"]
    assert gates["verdict"] == "blocked"
    assert "review_asset_gate" in gates["failed_gates"]


def test_issue_68_story223_blocks_verdict_only_asset_manifest_without_real_assets(tmp_path):
    gapp = load_gapp()
    refs = _write_ready_story223_review_refs(tmp_path)
    Path(refs["asset_file_manifest"]).write_text(json.dumps({
        "verdict": "ready",
        "counts": {"icon": 1, "launch_image": 1, "runtime_store_screenshot": 4},
        "assets": [],
    }), encoding="utf-8")
    gate = gapp._review_asset_gate({"artifacts": refs})

    assert gate["status"] == "blocked"
    assert "asset_file_manifest:no_assets" in gate["blockers"]


def test_issue_68_story223_blocks_asset_paths_outside_trusted_evidence_dirs(tmp_path):
    gapp = load_gapp()
    refs = _write_ready_story223_review_refs(tmp_path)
    outside_dir = tmp_path.parent / f"outside-assets-{tmp_path.name}"
    outside_asset = outside_dir / "runtime.png"
    _write_test_png(outside_asset, 390, 844)
    content = outside_asset.read_bytes()
    bad_asset = {
        "path": str(outside_asset),
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
        "dimensions": {"width": 390, "height": 844},
        "source": "runtime_capture",
        "role": "runtime_store_screenshot",
    }
    Path(refs["asset_file_manifest"]).write_text(json.dumps({
        "verdict": "ready",
        "counts": {"icon": 1, "launch_image": 1, "runtime_store_screenshot": 4},
        "assets": [bad_asset, bad_asset, bad_asset, bad_asset],
    }), encoding="utf-8")

    gate = gapp._review_asset_gate({"artifacts": refs})

    assert gate["status"] == "blocked"
    assert any("existing_file" in blocker for blocker in gate["blockers"])


def test_issue_68_story223_blocks_asset_dimension_lies(tmp_path):
    gapp = load_gapp()
    refs = _write_ready_story223_review_refs(tmp_path)
    asset_manifest = json.loads(Path(refs["asset_file_manifest"]).read_text(encoding="utf-8"))
    asset_manifest["assets"][0]["dimensions"] = {"width": 1, "height": 1}
    Path(refs["asset_file_manifest"]).write_text(json.dumps(asset_manifest), encoding="utf-8")

    gate = gapp._review_asset_gate({"artifacts": refs})

    assert gate["status"] == "blocked"
    assert any("dimensions_match" in blocker for blocker in gate["blockers"])


def test_issue_68_story223_bare_ios_acceptance_verdict_does_not_close_runtime_lane():
    gapp = load_gapp()
    manifest = {"platform": "ios", "steps": {"ios_acceptance": {"verdict": "pass"}}, "artifacts": {}, "production_bundle": {}}

    assert gapp.final_manifest_status(SimpleNamespace(platform="ios", acceptance=True), manifest) == "fail"
    gate = gapp._ios_lane_gate(SimpleNamespace(platform="ios"), manifest)
    assert gate["status"] == "blocked"
    assert gate["blocker_code"] == "ios_runtime_evidence_missing"


def test_issue_68_story223_forged_ios_runtime_evidence_does_not_close_lane(tmp_path):
    gapp = load_gapp()
    fake_bundle = tmp_path / "Runner.app"
    fake_bundle.mkdir()
    fake_screenshot = tmp_path / "not-a-screenshot.txt"
    fake_screenshot.write_text("not an image", encoding="utf-8")
    manifest = {
        "platform": "ios",
        "steps": {
            "ios_acceptance": {
                "verdict": "pass",
                "runtime_startup_pass": True,
                "app_bundle": str(fake_bundle),
                "first_screen": {"screenshot_present": True, "screenshot_path": str(fake_screenshot)},
            },
            "ios_build": {"status": "success", "build_exit_code": 0, "app_bundle_path": str(fake_bundle)},
        },
        "artifacts": {},
        "production_bundle": {},
    }

    assert gapp.final_manifest_status(SimpleNamespace(platform="ios", acceptance=True), manifest) == "fail"
    gate = gapp._ios_lane_gate(SimpleNamespace(platform="ios"), manifest)
    assert gate["status"] == "blocked"
    assert gate["blocker_code"] == "ios_runtime_evidence_missing"


def test_issue_68_story223_ios_runtime_missing_cannot_be_closed_by_feature_acceptance(tmp_path):
    gapp = load_gapp()
    manifest = {
        "platform": "ios",
        "steps": {"ios_feature_acceptance": {"verdict": "pass", "status": "pass"}},
        "artifacts": _write_ready_story223_review_refs(tmp_path),
        "production_bundle": {},
    }

    assert gapp.final_manifest_status(SimpleNamespace(platform="ios", acceptance=True), manifest) == "fail"
    reroute = gapp.acceptance_reroute(SimpleNamespace(platform="ios", acceptance=True), manifest)
    assert reroute["route"] == "bug_loop"
    gates = gapp.evaluate_story223_package_gates(SimpleNamespace(platform="ios"), manifest)
    assert gates["ios_lane_gate"]["status"] == "blocked"
    assert gates["verdict"] == "blocked"


def test_issue_68_story223_ios_runtime_acceptance_can_close_ios_lane_with_feature_actions_advisory(tmp_path):
    gapp = load_gapp()
    appspec_path = tmp_path / "appspec.json"
    feature_path = tmp_path / "feature_inventory.json"
    ios_feature_path = tmp_path / "ios_feature_acceptance_report.json"
    appspec_path.write_text(json.dumps({
        "version": 1,
        "name": "snagpad",
        "app": {"display_name": "SnagPad", "template": "list_detail"},
        "user_value": "Track apartment handover defects",
        "pages": [{"id": "dashboard"}, {"id": "items"}, {"id": "settings"}],
        "flows": [{"id": "main_flow", "steps": ["open_dashboard", "review_kpis", "open_items", "inspect_detail"]}],
        "visual": {"style": "modern"},
        "domain": {"entities": [{"name": "Snag"}]},
    }), encoding="utf-8")
    feature_path.write_text(json.dumps({"features": [{"id": "dashboard"}, {"id": "items"}, {"id": "settings"}]}), encoding="utf-8")
    ios_feature_path.write_text(json.dumps({"verdict": "blocked", "blocker_code": "unsupported_ios_action_step"}), encoding="utf-8")
    ios_bundle = tmp_path / "Runner.app"
    ios_bundle.mkdir()
    (ios_bundle / "Info.plist").write_text("<plist><dict></dict></plist>", encoding="utf-8")
    ios_screenshot = tmp_path / "ios_first_screen.png"
    _write_test_png(ios_screenshot, 390, 844)
    manifest = {
        "platform": "ios",
        "artifacts": {
            "appspec": str(appspec_path),
            "feature_inventory": str(feature_path),
            "ios_feature_acceptance_report": str(ios_feature_path),
            **_write_ready_story223_review_refs(tmp_path),
        },
        "production_bundle": {},
        "steps": {
            "ios_acceptance": {
                "verdict": "pass",
                "runtime_startup_pass": True,
                "app_bundle": str(ios_bundle),
                "first_screen": {"screenshot_present": True, "screenshot_path": str(ios_screenshot)},
            },
            "ios_build": {"status": "success", "app_bundle_path": str(ios_bundle)},
            "ios_feature_acceptance": {"verdict": "blocked", "status": "blocked"},
        },
    }

    gates = gapp.evaluate_story223_package_gates(SimpleNamespace(platform="ios"), manifest)

    assert gates["ios_lane_gate"]["status"] == "pass"
    assert gates["ios_lane_gate"]["feature_acceptance_policy"] == "advisory_when_ios_runtime_startup_passes"
    assert gates["acceptance_gate"]["status"] == "pass"
    assert gates["product_quality_semantic_gate"]["status"] == "pass"
    assert gates["failed_gates"] == []
    assert gates["verdict"] == "pass"
    assert gapp.final_manifest_status(SimpleNamespace(platform="ios", acceptance=True), manifest) == "pass"
    reroute = gapp.acceptance_reroute(SimpleNamespace(platform="ios", acceptance=True), manifest)
    assert reroute["route"] == "delivered"


if __name__ == "__main__":
    test_issue_68_offline_market_and_competitor_artifacts_do_not_claim_live_readback()
    test_issue_68_live_market_readback_removes_offline_seed_risk_but_keeps_competitor_pending()
    test_issue_68_live_competitor_readback_removes_competitor_pending_when_enabled()
    test_issue_68_failure_readback_pins_downstream_compliance_owner_not_creative_failure()
    print("PASS: issue 68 A-package readback tests")
