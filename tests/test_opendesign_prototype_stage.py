#!/usr/bin/env python3
"""Issue #80 regression tests for OpenDesign PrototypeDesignStage."""

from __future__ import annotations

import argparse
import importlib.util
import json
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"


def load_gapp():
    spec = importlib.util.spec_from_file_location("gapp_issue_80", GAPP_PATH)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _appspec() -> dict:
    return {
        "app": {"display_name": "Field Pulse", "template": "list_detail"},
        "domain": {"scenario": "field operations"},
        "pages": [
            {"id": "home", "purpose": "status overview"},
            {"id": "quick_add", "purpose": "fast capture"},
            {"id": "detail_review", "purpose": "review item history"},
            {"id": "insights", "purpose": "readback trends"},
        ],
        "flows": [{"steps": ["open", "capture", "review", "export"]}],
    }


def test_opendesign_prototype_stage_writes_real_refs_and_fails_closed_without_runtime(monkeypatch):
    gapp = load_gapp()
    monkeypatch.delenv("GAPP_OPENDESIGN_PROTOTYPE_ENABLED", raising=False)
    monkeypatch.delenv("GAPP_OPENDESIGN_RUNTIME_VERIFIED", raising=False)
    monkeypatch.delenv("GAPP_OPENDESIGN_NODE_BIN", raising=False)
    monkeypatch.delenv("GAPP_OPENDESIGN_BIN", raising=False)

    with tempfile.TemporaryDirectory() as raw:
        stage = gapp.write_prototype_design_stage(
            intent="field operator checklist",
            output_dir=Path(raw) / "prototype_design",
            appspec=_appspec(),
            creative_stage={"selected_concept": {"name": "Field Pulse"}},
        )

        assert stage["status"] == "blocked"
        assert stage["adapter"]["provider"] == "open-design"
        assert stage["adapter"]["fail_closed"] is True
        assert stage["gate"]["runtime_verified"] is False
        assert {item["code"] for item in stage["gate"]["blockers"]} >= {"opendesign_runtime_unavailable"}
        for key in ["prototype_manifest", "prototype_storyboard", "prototype_gate_report"]:
            ref = stage["artifacts"][key]
            assert ref["exists"] is True
            assert ref["sha256"]
            assert ref["size_bytes"] > 0


def test_opendesign_prototype_stage_can_verify_packaged_cli_artifact(monkeypatch, tmp_path: Path):
    gapp = load_gapp()
    fake_node = tmp_path / "fake-node"
    fake_od = tmp_path / "daemon-cli.mjs"
    fake_od.write_text("// fake", encoding="utf-8")
    fake_node.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "args=sys.argv[2:]\n"
        "if args[:2]==['project','create']:\n"
        "    print(json.dumps({'project': {'id': 'proj-issue80'}, 'conversationId': 'conv-issue80'}))\n"
        "elif args[:2]==['artifacts','create']:\n"
        "    print(json.dumps({'ok': True, 'file': {'path': 'prototype/prototype_storyboard.html', 'size': 123, 'artifactManifest': {'exports': ['html','zip']}}}))\n"
        "else:\n"
        "    print(json.dumps({'ok': False, 'args': args}))\n"
        "    sys.exit(2)\n",
        encoding="utf-8",
    )
    fake_node.chmod(0o755)
    monkeypatch.setenv("GAPP_OPENDESIGN_PROTOTYPE_ENABLED", "1")
    monkeypatch.setenv("GAPP_OPENDESIGN_NODE_BIN", str(fake_node))
    monkeypatch.setenv("GAPP_OPENDESIGN_BIN", str(fake_od))
    monkeypatch.setenv("GAPP_OPENDESIGN_DAEMON_URL", "http://127.0.0.1:57172")

    stage = gapp.write_prototype_design_stage(
        intent="field operator checklist",
        output_dir=tmp_path / "prototype_design",
        appspec=_appspec(),
        creative_stage={"selected_concept": {"name": "Field Pulse"}},
    )

    assert stage["status"] == "pass"
    runtime = stage["adapter"]["runtime_result"]
    assert runtime["project_id"] == "proj-issue80"
    assert runtime["artifact_response"]["ok"] is True
    assert stage["artifacts"]["opendesign_html_prototype"]["exists"] is True


def test_opendesign_prototype_gate_accepts_verified_runtime_refs(tmp_path: Path):
    gapp = load_gapp()
    storyboard = tmp_path / "prototype_storyboard.md"
    storyboard.write_text("# storyboard\n", encoding="utf-8")
    manifest_path = tmp_path / "prototype_manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    payload = {
        "adapter": {"provider": "open-design", "status": "pass", "runtime_verified": True},
        "screens": [{"screen_id": f"screen_{i}"} for i in range(4)],
        "artifact_refs": {
            "prototype_storyboard": gapp.artifact_ref(storyboard),
            "prototype_manifest": gapp.artifact_ref(manifest_path),
        },
    }

    gate = gapp.evaluate_prototype_design_gate(payload)

    assert gate["status"] == "pass"
    assert gate["screen_count"] == 4
    assert gate["blockers"] == []


def _quality_inputs(tmp_path: Path, gapp, prototype_manifest: Path) -> tuple[dict, dict, argparse.Namespace, Path]:
    package_profile = tmp_path / "package_profile.json"
    package_profile.write_text("{}", encoding="utf-8")
    evidence_pack = tmp_path / "evidence_pack.json"
    evidence_pack.write_text("{}", encoding="utf-8")
    market_dir = tmp_path / "market_intelligence"
    market_dir.mkdir(exist_ok=True)
    (market_dir / "market_readback.json").write_text("{}", encoding="utf-8")
    creative_dir = tmp_path / "creative_stage"
    creative_dir.mkdir(exist_ok=True)
    screen_blueprints = creative_dir / "screen_blueprints.json"
    screen_blueprints.write_text(json.dumps({"screens": [{"screen_id": str(i)} for i in range(4)]}), encoding="utf-8")
    story223_path = tmp_path / "story223_package_gates.json"
    story223_path.write_text("{}", encoding="utf-8")
    manifest = {
        "artifacts": {
            "package_profile": str(package_profile),
            "evidence_pack": str(evidence_pack),
            "prototype_manifest": str(prototype_manifest),
        },
        "steps": {"prototype_design": {"status": "pass"}},
        "production_bundle": {
            "market_intelligence": gapp.artifact_ref(market_dir),
            "creative_stage": gapp.artifact_ref(creative_dir),
            "screen_blueprints": gapp.artifact_ref(screen_blueprints),
        },
    }
    story223_gates = {
        "verdict": "pass",
        "failed_gates": [],
        "product_quality_semantic_gate": {"status": "pass"},
        "review_asset_gate": {"status": "pass"},
        "ios_lane_gate": {"status": "pass"},
        "acceptance_gate": {"status": "pass"},
    }
    return manifest, story223_gates, argparse.Namespace(enforce_package_readiness_gates=True), story223_path


def test_package_quality_verdict_blocks_when_opendesign_prototype_not_verified(tmp_path: Path):
    gapp = load_gapp()
    prototype_manifest = tmp_path / "prototype_manifest.json"
    prototype_manifest.write_text("{}", encoding="utf-8")
    manifest, story223_gates, args, story223_path = _quality_inputs(tmp_path, gapp, prototype_manifest)
    manifest["steps"]["prototype_design"] = {"status": "blocked", "runtime_verified": False}

    verdict = gapp.build_package_quality_verdict(
        args=args,
        manifest=manifest,
        story223_gates=story223_gates,
        story223_gate_path=story223_path,
    )

    assert verdict["verdict"] == "blocked"
    assert "opendesign_prototype_design" in verdict["blocked_checks"]
    assert "prototype_design_screen_blueprints" in verdict["blocked_checks"]
    assert verdict["checks"]["opendesign_prototype_design"]["blocker_code"] == "opendesign_prototype_not_verified"


def test_package_quality_verdict_consumes_verified_opendesign_manifest(tmp_path: Path):
    gapp = load_gapp()
    storyboard = tmp_path / "prototype_storyboard.md"
    storyboard.write_text("# storyboard\n", encoding="utf-8")
    prototype_manifest = tmp_path / "prototype_manifest.json"
    prototype_payload = {
        "adapter": {"provider": "open-design", "status": "pass", "runtime_verified": True},
        "screens": [{"screen_id": f"screen_{i}", "purpose": "validated product state"} for i in range(4)],
        "artifact_refs": {
            "prototype_storyboard": gapp.artifact_ref(storyboard),
            "prototype_manifest": gapp.artifact_ref(prototype_manifest),
        },
    }
    prototype_manifest.write_text(json.dumps(prototype_payload), encoding="utf-8")
    prototype_payload["artifact_refs"]["prototype_manifest"] = gapp.artifact_ref(prototype_manifest)
    prototype_manifest.write_text(json.dumps(prototype_payload), encoding="utf-8")
    manifest, story223_gates, args, story223_path = _quality_inputs(tmp_path, gapp, prototype_manifest)

    verdict = gapp.build_package_quality_verdict(
        args=args,
        manifest=manifest,
        story223_gates=story223_gates,
        story223_gate_path=story223_path,
    )

    assert verdict["verdict"] == "pass"
    assert "opendesign_prototype_design" not in verdict["blocked_checks"]
    assert "prototype_design_screen_blueprints" not in verdict["blocked_checks"]
    assert verdict["checks"]["opendesign_prototype_design"]["evidence_ref"]["prototype_gate"]["runtime_verified"] is True


def test_readme_documents_opendesign_enablement_boundary():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    for required in [
        "GAPP_OPENDESIGN_PROTOTYPE_ENABLED=1",
        "GAPP_OPENDESIGN_DAEMON_URL",
        "telemetry",
        "fail-closed",
        "prototype_design/prototype_manifest.json",
        "package_profile.json",
        "evidence_pack.json",
    ]:
        assert required in readme


def test_package_profile_and_evidence_pack_are_written_before_late_gates(tmp_path: Path):
    gapp = load_gapp()
    paths = {
        "appspec": tmp_path / "appspec.yaml",
        "market_intelligence": tmp_path / "market_intelligence",
        "creative_stage": tmp_path / "creative_stage",
        "prototype_design": tmp_path / "prototype_design",
        "package_profile": tmp_path / "package_profile.json",
        "evidence_pack": tmp_path / "evidence_pack.json",
    }
    for key in ["market_intelligence", "creative_stage", "prototype_design"]:
        paths[key].mkdir()
    paths["appspec"].write_text("app: {}\n", encoding="utf-8")
    prototype_manifest = paths["prototype_design"] / "prototype_manifest.json"
    prototype_manifest.write_text("{}", encoding="utf-8")
    manifest = {"intent": "field checklist", "slug": "field-checklist", "run_id": "run-1", "platforms": ["android", "ios"], "artifacts": {}, "production_bundle": {}, "steps": {}}
    prototype_stage = {
        "status": "pass",
        "prototype_manifest": str(prototype_manifest),
        "adapter": {"runtime_verified": True},
        "gate": {"screen_count": 4},
    }

    gapp.write_package_profile_and_evidence_pack(
        paths=paths,
        manifest=manifest,
        appspec={"app": {"display_name": "Field Checklist", "platforms": ["android", "ios"], "template": "list_detail"}},
        market_intelligence={"status": "pass"},
        creative_stage={"status": "pass", "selected_concept": {"name": "Ops Board"}},
        prototype_stage=prototype_stage,
    )

    assert paths["package_profile"].exists()
    assert paths["evidence_pack"].exists()
    assert manifest["artifacts"]["package_profile"] == str(paths["package_profile"])
    assert manifest["production_bundle"]["evidence_pack"]["exists"] is True

