#!/usr/bin/env python3
"""Issue #84 deep-fix regressions for real iOS/A-package chain quality."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPILE_PATH = REPO_ROOT / "skills" / "flutter-appspec-compiler" / "compile.py"
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"
TEMPLATE_PATH = REPO_ROOT / "skills" / "flutter-template-runtime" / "generate.py"
FIELD_VISIT_INTENT = "为现场销售和运营人员生成一个iOS优先的客户拜访行动项追踪App：记录客户、下一步行动、优先级、截止日期和跟进状态，支持今日待办总览与完成进度。"


def load_module(path: Path, name: str):
    module_paths = [
        REPO_ROOT,
        COMPILE_PATH.parent,
        GAPP_PATH.parent,
        TEMPLATE_PATH.parent,
    ]
    previous_path = list(sys.path)
    try:
        for module_path in reversed(module_paths):
            module_path_str = str(module_path)
            if module_path_str not in sys.path:
                sys.path.insert(0, module_path_str)
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path[:] = previous_path


def test_field_visit_compiler_productizes_name_and_domain_model():
    compiler = load_module(COMPILE_PATH, "issue84_compile")

    appspec = compiler.compile_appspec(FIELD_VISIT_INTENT)

    assert appspec["app"]["display_name"] == "Customer Visit Pulse"
    assert not appspec["app"]["display_name"].startswith("为现场销售")
    assert appspec["app"]["template"] == "list_detail"
    domain = appspec["domain"]
    fields = set(domain["entities"][0]["fields"])
    assert {"customer", "next_action", "priority", "due_date", "status"}.issubset(fields)
    round_tripped = compiler.yaml.safe_load(
        compiler.yaml.safe_dump(appspec, allow_unicode=True, default_flow_style=False, sort_keys=False)
    )
    assert round_tripped["domain"]["kpis"] == [["Visits", "18"], ["Due Today", "6"], ["Closed", "72%"]]
    sample_blob = json.dumps(domain["sample_data"], ensure_ascii=False)
    assert "ACME Retail" in sample_blob
    assert "Review project plan" not in sample_blob
    assert "Send weekly report" not in sample_blob


def test_product_tier_runtime_uses_domain_data_and_detail_flow_not_raw_prompt():
    compiler = load_module(COMPILE_PATH, "issue84_compile_runtime")
    template = load_module(TEMPLATE_PATH, "issue84_template")
    appspec = compiler.compile_appspec(FIELD_VISIT_INTENT)

    main_dart = template._build_product_main_dart(appspec)

    assert "Customer Visit Pulse" in main_dart
    assert "为现场销售" not in main_dart
    assert "ACME Retail" in main_dart
    assert "Next action" in main_dart
    assert "Priority" in main_dart
    assert "Follow-up log" in main_dart
    assert "DetailPage" in main_dart
    assert "Navigator.of(context).push" in main_dart
    assert "Review project plan" not in main_dart
    assert "Send weekly report" not in main_dart
    assert "Organize workspace" not in main_dart


def test_package_quality_resolves_file_backed_evidence_after_final_manifest_overwrite(tmp_path: Path):
    gapp = load_module(GAPP_PATH, "issue84_gapp")
    package_profile = tmp_path / "package_profile.json"
    package_profile.write_text("{}", encoding="utf-8")
    evidence_pack = tmp_path / "evidence_pack.json"
    evidence_pack.write_text("{}", encoding="utf-8")
    market_dir = tmp_path / "market_intelligence"
    market_dir.mkdir()
    (market_dir / "market_readback.json").write_text("{}", encoding="utf-8")
    creative_dir = tmp_path / "creative_stage"
    creative_dir.mkdir()
    screen_blueprints = creative_dir / "screen_blueprints.json"
    screen_blueprints.write_text(json.dumps({"screens": [{"screen_id": str(i)} for i in range(4)]}), encoding="utf-8")
    storyboard = tmp_path / "prototype_storyboard.md"
    storyboard.write_text("# storyboard\n", encoding="utf-8")
    prototype_manifest = tmp_path / "prototype_manifest.json"
    payload = {
        "adapter": {"provider": "open-design", "status": "pass", "runtime_verified": True},
        "screens": [{"screen_id": f"screen_{i}"} for i in range(4)],
        "artifact_refs": {"prototype_storyboard": gapp.artifact_ref(storyboard)},
    }
    prototype_manifest.write_text(json.dumps(payload), encoding="utf-8")
    payload["artifact_refs"]["prototype_manifest"] = gapp.artifact_ref(prototype_manifest)
    prototype_manifest.write_text(json.dumps(payload), encoding="utf-8")

    # Simulates the final manifest rebuild path: artifacts may be re-created from
    # delivery outputs, while production_bundle/artifact_refs retain file-backed
    # early evidence. The verdict must still find the files.
    manifest = {
        "artifacts": {},
        "production_bundle": {
            "market_intelligence": gapp.artifact_ref(market_dir),
            "package_profile": gapp.artifact_ref(package_profile),
            "evidence_pack": gapp.artifact_ref(evidence_pack),
            "creative_stage": gapp.artifact_ref(creative_dir),
            "screen_blueprints": gapp.artifact_ref(screen_blueprints),
            "prototype_manifest": gapp.artifact_ref(prototype_manifest),
        },
        "artifact_refs": {},
        "steps": {"prototype_design": {"status": "pass"}},
    }
    story223_gates = {
        "verdict": "pass",
        "failed_gates": [],
        "product_quality_semantic_gate": {"status": "pass"},
        "review_asset_gate": {"status": "pass"},
        "ios_lane_gate": {"status": "pass"},
        "acceptance_gate": {"status": "pass"},
    }

    verdict = gapp.build_package_quality_verdict(
        args=argparse.Namespace(enforce_package_readiness_gates=True),
        manifest=manifest,
        story223_gates=story223_gates,
        story223_gate_path=tmp_path / "story223_package_gates.json",
    )

    assert verdict["verdict"] == "pass"
    assert "package_profile" not in verdict["blocked_checks"]
    assert "evidence_pack_learning_loop" not in verdict["blocked_checks"]
    assert "opendesign_prototype_design" not in verdict["blocked_checks"]


def test_product_quality_blocks_field_visit_generic_demo_data():
    gapp = load_module(GAPP_PATH, "issue84_gapp_gate")
    bad_appspec = {
        "app": {"display_name": "Customer Visit Pulse", "template": "list_detail"},
        "user_value": FIELD_VISIT_INTENT,
        "visual": {"primary_color": "#2563EB"},
        "pages": [{"id": "home"}, {"id": "detail"}],
        "flows": [{"steps": ["open", "review", "inspect", "update"]}],
        "domain": {
            "entities": [{"name": "Task", "fields": ["title", "due_date", "priority"]}],
            "sample_data": [{"title": "Review project plan", "due_date": "Today", "priority": "High"}],
        },
    }

    gate = gapp.evaluate_product_quality_semantic_gate(bad_appspec)
    blocker_codes = {item["code"] for item in gate["blockers"]}

    assert gate["status"] == "blocked"
    assert "field_visit_domain_model_missing" in blocker_codes
    assert "generic_demo_task_data" in blocker_codes


def test_customer_support_intent_is_not_misrouted_to_field_visit_chain():
    compiler = load_module(COMPILE_PATH, "issue84_compile_customer_support")

    appspec = compiler.compile_appspec("生成一个客户支持FAQ App，整理常见问题、服务流程和联系入口。")

    assert appspec["app"]["display_name"] != "Customer Visit Pulse"
    assert appspec["domain"].get("scenario") != "field_sales_customer_visit_action_tracking"


def test_product_quality_does_not_apply_field_visit_blockers_to_customer_support():
    gapp = load_module(GAPP_PATH, "issue84_gapp_customer_support_gate")
    support_appspec = {
        "app": {"display_name": "Customer Support Hub", "template": "list_detail"},
        "user_value": "生成一个客户支持FAQ App，整理常见问题、服务流程和联系入口。",
        "visual": {"primary_color": "#2563EB"},
        "pages": [{"id": "home"}, {"id": "faq"}, {"id": "contact"}],
        "flows": [{"steps": ["open", "browse_faq", "read_answer", "contact_support"]}],
        "domain": {
            "entities": [{"name": "FAQ", "fields": ["question", "answer", "category"]}],
            "sample_data": [{"question": "How do I contact support?", "answer": "Use the contact entry."}],
        },
    }

    gate = gapp.evaluate_product_quality_semantic_gate(support_appspec)
    blocker_codes = {item["code"] for item in gate["blockers"]}

    assert "field_visit_domain_model_missing" not in blocker_codes
    assert "generic_demo_task_data" not in blocker_codes


def test_cli_summary_has_built_quality_blocked_wording():
    text = GAPP_PATH.read_text(encoding="utf-8")
    assert "GAPP BUILT / QUALITY BLOCKED" in text
    assert "manifest status" in text
    assert "package quality" in text
