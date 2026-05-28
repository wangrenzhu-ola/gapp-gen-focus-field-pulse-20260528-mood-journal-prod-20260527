#!/usr/bin/env python3
"""Focused checks for 巨风灵光 source-repo handoff."""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_PATH = REPO_ROOT / "skills/flutter-app-generator/gapp.py"
SOURCE_REPO_PATH = REPO_ROOT / "skills/flutter-app-generator/source_repo.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def make_project(root: Path) -> Path:
    project = root / "generated" / "focus_app"
    (project / "lib").mkdir(parents=True)
    (project / "android" / "app").mkdir(parents=True)
    (project / "build" / "app").mkdir(parents=True)
    (project / ".dart_tool").mkdir()
    (project / ".gradle").mkdir()
    (project / "pubspec.yaml").write_text("name: focus_app\ndescription: test\n", encoding="utf-8")
    (project / "lib" / "main.dart").write_text("void main() {}\n", encoding="utf-8")
    (project / "build" / "app" / "junk.txt").write_text("cache", encoding="utf-8")
    (project / ".dart_tool" / "package_config.json").write_text("{}", encoding="utf-8")
    (project / ".gradle" / "state.bin").write_text("cache", encoding="utf-8")
    (project / "android" / "local.properties").write_text("sdk.dir=/tmp/android\n", encoding="utf-8")
    (project / "android" / "app" / "upload-keystore.jks").write_text("binary", encoding="utf-8")
    return project


def make_artifacts(root: Path) -> dict[str, Path]:
    paths = {
        "appspec": root / "appspec.yaml",
        "manifest": root / "gapp_manifest.json",
        "review_assets": root / "review_assets",
        "acceptance": root / "acceptance",
        "product_report_md": root / "product_report.md",
        "product_report_json": root / "product_report.json",
        "product_readiness_report_md": root / "product_readiness_report.md",
        "product_readiness_report_json": root / "product_readiness_report.json",
        "qa_report": root / "qa_report.md",
        "compliance_report": root / "compliance_report.md",
        "acceptance_report": root / "acceptance_report.md",
    }
    paths["appspec"].write_text("app:\n  display_name: Focus App\n", encoding="utf-8")
    paths["manifest"].write_text(json.dumps({"schema_version": "gapp-manifest.v2", "run_id": "run-193"}), encoding="utf-8")
    paths["review_assets"].mkdir()
    (paths["review_assets"] / "manifest.json").write_text("{}", encoding="utf-8")
    paths["acceptance"].mkdir()
    (paths["acceptance"] / "acceptance_report.json").write_text('{"verdict":"pass"}', encoding="utf-8")
    for key in ["product_report_md", "product_readiness_report_md", "qa_report", "compliance_report", "acceptance_report"]:
        paths[key].write_text(f"# {key}\n", encoding="utf-8")
    for key in ["product_report_json", "product_readiness_report_json"]:
        paths[key].write_text("{}", encoding="utf-8")
    return paths


def main() -> int:
    source_repo = load_module("source_repo_module", SOURCE_REPO_PATH)
    gapp = load_module("gapp_module_for_source_repo", GAPP_PATH)
    parser = gapp.build_parser()
    parsed = parser.parse_args([
        "generate",
        "test app",
        "--stage-source-repo",
        "--run-id",
        "run-193",
        "--human-acceptance-owner",
        "吴子荣",
    ])
    assert parsed.source_repo_mode == "stage"
    assert parsed.run_id == "run-193"
    assert parsed.human_acceptance_owner == "吴子荣"

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        project = make_project(root)
        paths = make_artifacts(root)
        config = source_repo.SourceRepoConfig(
            owner="wangrenzhu-ola",
            prefix="jufeng-lingguang",
            run_id="run-193",
            slug="focus-app",
            app_display_name="Focus App",
            human_acceptance_owner="吴子荣",
            publish=False,
        )
        evidence = source_repo.publish_source_repo(
            project_dir=project,
            output_root=root,
            paths=paths,
            manifest={"schema_version": "gapp-manifest.v2", "slug": "focus-app", "run_id": "run-193"},
            config=config,
        )
        staging = Path(evidence["staging_path"])
        assert evidence["status"] == "staged_only", evidence
        assert evidence["audit"]["verdict"] == "pass", evidence["audit"]
        assert (staging / "README.md").is_file()
        assert "吴子荣" in (staging / "README.md").read_text(encoding="utf-8")
        assert (staging / "pubspec.yaml").is_file()
        assert (staging / "lib" / "main.dart").is_file()
        assert (staging / "gapp_artifacts" / "appspec.yaml").is_file()
        assert (staging / "gapp_artifacts" / "gapp_manifest.json").is_file()
        assert not (staging / "build").exists()
        assert not (staging / ".dart_tool").exists()
        assert not (staging / ".gradle").exists()
        assert not (staging / "android" / "local.properties").exists()
        assert not (staging / "android" / "app" / "upload-keystore.jks").exists()
        assert "local.properties" in "\n".join(evidence["skipped_paths"])
        assert evidence["local_commit_sha"]
        readback = subprocess.run(["git", "show", "--stat", "--oneline", "HEAD"], cwd=staging, capture_output=True, text=True)
        assert readback.returncode == 0, readback.stderr
        assert "generated source" in readback.stdout or "Add generated source" in readback.stdout

    print("PASS: gapp source repo staging excludes caches and records clone handoff metadata")
    return 0


def test_source_repo_handoff() -> None:
    assert main() == 0


if __name__ == "__main__":
    raise SystemExit(main())
