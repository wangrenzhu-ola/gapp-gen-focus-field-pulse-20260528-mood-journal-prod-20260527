#!/usr/bin/env python3
"""Issue #93 regression coverage for P3 QA project-evidence binding."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"


def load_gapp():
    spec = importlib.util.spec_from_file_location("gapp_issue93", GAPP_PATH)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def write_project(root: Path, *, summary: bool = True, summary_project_dir: str | None = None) -> tuple[Path, dict]:
    project = root / "generated" / "worktrip_companion_ios_app_bus"
    (project / "lib").mkdir(parents=True)
    (project / "lib" / "main.dart").write_text(
        "class WorkTripCompanionApp { final title = 'WorkTrip Companion iOS app'; }\n",
        encoding="utf-8",
    )
    summary_data = {
        "project_name": "worktrip_companion_ios_app_bus",
        "project_dir": summary_project_dir or str(project),
        "template": "list_detail",
        "display_name": "WorkTrip Companion iOS app",
        "flutter_analyze_passed": True,
        "blocker": None,
    }
    if summary:
        (project / "generation_summary.json").write_text(json.dumps(summary_data), encoding="utf-8")
    return project, summary_data


def test_issue93_old_review_manifest_schema_passes_when_project_and_summary_bind(tmp_path):
    gapp = load_gapp()
    project, summary = write_project(tmp_path)
    review_manifest = {
        "version": 1,
        "app_name": "WorkTrip Companion iOS app",
        "platforms": ["ios"],
        "compliance": {
            "features_match_implementation": True,
            "no_platform_misinformation": True,
            "no_review_deception": True,
            "traceable_to_appspec": True,
        },
    }

    result = gapp.evaluate_qa_project_evidence(review_manifest, project, summary)

    assert result["ready"] is True, result
    assert result["blockers"] == []
    assert result["generation_summary"].endswith("generation_summary.json")


def test_issue93_missing_generation_summary_stays_blocked_with_precise_path(tmp_path):
    gapp = load_gapp()
    project, summary = write_project(tmp_path, summary=False)

    result = gapp.evaluate_qa_project_evidence(
        {"compliance": {"features_match_implementation": True}},
        project,
        summary,
    )

    assert result["ready"] is False
    assert result["blockers"][0]["code"] == "generation_summary_missing"
    assert result["blockers"][0]["field"] == "generation_summary"
    assert result["blockers"][0]["path"] == str(project / "generation_summary.json")


def test_issue93_review_manifest_project_dir_mismatch_is_blocked(tmp_path):
    gapp = load_gapp()
    project, summary = write_project(tmp_path)
    other_project = tmp_path / "generated" / "other_app"
    review_manifest = {
        "compliance": {
            "project_evidence_ready": True,
            "project_evidence": {
                "status": "ready",
                "project_dir": str(other_project),
                "main_dart": str(other_project / "lib" / "main.dart"),
            },
        },
    }

    result = gapp.evaluate_qa_project_evidence(review_manifest, project, summary)

    assert result["ready"] is False
    assert result["blockers"][0]["code"] == "review_manifest_project_dir_mismatch"
    assert result["blockers"][0]["field"] == "compliance.project_evidence.project_dir"
    assert result["blockers"][0]["expected"] == gapp.canonical_path_value(project)


def test_issue93_ios_lane_remains_unsigned_simulator_without_signing_requirement():
    gapp = load_gapp()
    args = type("Args", (), {"ios_simulator_target": None})()

    contract = gapp.ios_contract(args, "ios")

    assert contract["lane"] == "unsigned_simulator_preview"
    assert contract["device_signing"] == "not_required_for_simulator"
    assert contract["app_store_submission"] == "out_of_scope"
