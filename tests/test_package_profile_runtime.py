#!/usr/bin/env python3
"""Smoke tests for Story #48 PackageProfile runtime bridge."""

from __future__ import annotations

import importlib.util
import json
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PATH = REPO_ROOT / "skills" / "package-profile-runtime" / "package_profile_runtime.py"
SAMPLE_PATH = REPO_ROOT / "examples" / "package-profile" / "sanitized_a_package.json"


def load_module():
    spec = importlib.util.spec_from_file_location("package_profile_runtime", RUNTIME_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_sanitized_sample_maps_to_appspec_pipeline_and_redaction_report():
    module = load_module()
    with tempfile.TemporaryDirectory() as raw:
        summary = module.convert_profile(SAMPLE_PATH, Path(raw))
        assert summary["status"] == "blocked"
        assert summary["blocker_count"] == 1

        appspec = json.loads(Path(summary["appspec_path"]).read_text(encoding="utf-8"))
        pipeline = json.loads(Path(summary["pipeline_path"]).read_text(encoding="utf-8"))
        redaction = json.loads(Path(summary["redaction_report_path"]).read_text(encoding="utf-8"))

        assert appspec["name"] == "focus_launch_kit"
        assert appspec["app"]["display_name"] == "Focus Launch Kit"
        assert appspec["app"]["category"] == "productivity"
        assert appspec["app"]["template"] == "list_detail"
        assert appspec["store_metadata"]["keywords"] == ["launch checklist", "focus", "team"]
        assert appspec["package_profile"]["preserved_additional_fields"] == {
            "release_notes": "Preserved non-sensitive operator note."
        }
        assert pipeline["schema_version"] == "package-pipeline-runtime.v1"
        assert pipeline["status"] == "blocked"
        assert pipeline["stages"][1]["preserved_fields"] == ["release_notes"]

        classes = {item["field"]: item["classification"] for item in redaction["additional_field_classifications"]}
        assert classes["additionalFields.category"] == "consume"
        assert classes["additionalFields.release_notes"] == "preserve"
        assert classes["additionalFields.legacy_script"] == "reject"
        assert classes["additionalFields.feishu_cookie"] == "redact"
        assert redaction["preserved_additional_fields"] == {
            "release_notes": "Preserved non-sensitive operator note."
        }
        assert redaction["blockers"][0]["code"] == "sensitive_auth_field"
        assert "REDACTED_SAMPLE_COOKIE" not in json.dumps(redaction)
        assert "should not be executed" not in json.dumps(redaction)


if __name__ == "__main__":
    test_sanitized_sample_maps_to_appspec_pipeline_and_redaction_report()
    print("PASS: package profile runtime tests")
