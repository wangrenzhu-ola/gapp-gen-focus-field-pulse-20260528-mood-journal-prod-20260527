#!/usr/bin/env python3
"""Focused tests for Story #185 feature contract generation."""

from __future__ import annotations

import importlib.util
import json
import tempfile
from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parents[1]
FEATURE_CONTRACT_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "feature_contract.py"


def load_module():
    spec = importlib.util.spec_from_file_location("feature_contract", FEATURE_CONTRACT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def write_sample(tmp: Path, *, runtime: bool) -> tuple[Path, Path, Path, Path]:
    appspec = {
        "version": 1,
        "name": "focus_timer",
        "app": {
            "display_name": "Focus Timer",
            "category": "productivity",
            "template": "timer_tracker",
            "platforms": ["android"],
        },
        "user_value": "Run a simple Pomodoro timer",
        "flows": [{"id": "main_flow", "steps": ["open_home", "tap_start", "see_countdown"]}],
        "acceptance": ["timer starts from the home screen"],
    }
    appspec_path = tmp / "appspec.yaml"
    appspec_path.write_text(yaml.safe_dump(appspec, sort_keys=False), encoding="utf-8")

    project = tmp / "project"
    (project / "lib").mkdir(parents=True)
    main_dart = "Scaffold(home: Text('Focus Timer'))"
    if runtime:
        main_dart = "MaterialApp(home: HomePage()); class HomePage extends Widget { final labels = ['25:00', 'Start', 'Pause', 'Reset', 'Complete!']; }"
    (project / "lib" / "main.dart").write_text(main_dart, encoding="utf-8")

    review = tmp / "review_assets"
    (review / "screenshots").mkdir(parents=True)
    (review / "manifest.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    (review / "metadata_bundle.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    (review / "screenshots" / "scene_01.md").write_text("Start timer", encoding="utf-8")
    output = tmp / "feature_contract"
    return appspec_path, project, review, output


def write_custom_template_sample(tmp: Path) -> tuple[Path, Path, Path, Path]:
    appspec = {
        "version": 1,
        "name": "invoice_builder",
        "app": {
            "display_name": "Invoice Builder",
            "category": "business",
            "template": "invoice_builder",
            "platforms": ["android"],
        },
        "user_value": "Create invoices",
        "flows": [{"id": "main_flow", "steps": ["open_home", "create_invoice", "review_total"]}],
        "acceptance": ["can prepare an invoice"],
    }
    appspec_path = tmp / "appspec.yaml"
    appspec_path.write_text(yaml.safe_dump(appspec, sort_keys=False), encoding="utf-8")

    project = tmp / "project"
    (project / "lib").mkdir(parents=True)
    (project / "lib" / "main.dart").write_text(
        "MaterialApp(home: Scaffold(body: Text('Welcome')));",
        encoding="utf-8",
    )

    review = tmp / "review_assets"
    (review / "screenshots").mkdir(parents=True)
    (review / "manifest.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    (review / "screenshots" / "scene_01.md").write_text("Invoice builder", encoding="utf-8")
    output = tmp / "feature_contract"
    return appspec_path, project, review, output


def test_contract_emits_inventory_and_acceptance_plan():
    module = load_module()
    with tempfile.TemporaryDirectory() as raw:
        appspec, project, review, output = write_sample(Path(raw), runtime=True)
        summary = module.build_contracts(appspec_path=appspec, project_dir=project, review_assets_dir=review, output_dir=output)
        assert summary["blocked_feature_count"] == 0, summary

        inventory = json.loads((output / "feature_inventory.json").read_text(encoding="utf-8"))
        plan = json.loads((output / "feature_acceptance_plan.json").read_text(encoding="utf-8"))
        feature = inventory["features"][0]
        assert inventory["schema_version"] == "feature-inventory.v1"
        assert plan["schema_version"] == "feature-acceptance-plan.v1"
        assert feature["id"]
        assert feature["user_visible_name"] == "Focus Timer"
        assert feature["sources"]["appspec"]
        assert feature["sources"]["review_assets"]
        assert feature["sources"]["generated_project"]
        assert feature["sources"]["screenshots"]
        assert feature["runtime_surface"]["widgets"]
        assert feature["platform_coverage"]["android"] == "implemented"
        assert plan["functions"][0]["entry_point"] == "/"
        assert plan["functions"][0]["expected_evidence"]


def test_contract_blocks_screenshot_only_claim_without_runtime_surface():
    module = load_module()
    with tempfile.TemporaryDirectory() as raw:
        appspec, project, review, output = write_sample(Path(raw), runtime=False)
        summary = module.build_contracts(appspec_path=appspec, project_dir=project, review_assets_dir=review, output_dir=output)
        assert summary["blocked_feature_count"] > 0, summary
        assert "missing_runtime_surface" in summary["blocker_codes"], summary
        assert "screenshot_only_claim" in summary["blocker_codes"], summary


def test_contract_blocks_unknown_template_with_only_generic_flutter_shell():
    module = load_module()
    with tempfile.TemporaryDirectory() as raw:
        appspec, project, review, output = write_custom_template_sample(Path(raw))
        summary = module.build_contracts(appspec_path=appspec, project_dir=project, review_assets_dir=review, output_dir=output)
        assert summary["blocked_feature_count"] > 0, summary
        assert "missing_runtime_surface" in summary["blocker_codes"], summary
        assert "screenshot_only_claim" in summary["blocker_codes"], summary
        assert "unsupported_template_surface" in summary["blocker_codes"], summary

        inventory = json.loads((output / "feature_inventory.json").read_text(encoding="utf-8"))
        feature = inventory["features"][0]
        assert feature["status"] == "blocked"
        assert feature["runtime_surface"]["matched_signals"] == []


if __name__ == "__main__":
    test_contract_emits_inventory_and_acceptance_plan()
    test_contract_blocks_screenshot_only_claim_without_runtime_surface()
    test_contract_blocks_unknown_template_with_only_generic_flutter_shell()
    print("PASS: feature contract tests")
