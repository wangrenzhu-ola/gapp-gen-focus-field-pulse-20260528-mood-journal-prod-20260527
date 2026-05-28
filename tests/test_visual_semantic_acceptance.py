#!/usr/bin/env python3
"""Checks for first-screen visual semantic acceptance reporting."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
ACCEPTANCE_PATH = REPO_ROOT / "skills/flutter-blackbox-acceptance/acceptance.py"


def load_acceptance_module():
    spec = importlib.util.spec_from_file_location("acceptance_module", ACCEPTANCE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_project(
    root: Path,
    *,
    main_dart: str,
    appspec_name: str = "Focus Timer",
    display_name: str | None = None,
) -> tuple[Path, Path, Path, Path]:
    project = root / "project"
    review_assets = root / "review_assets"
    appspec = root / "appspec.yaml"
    apk = root / "app-debug.apk"

    (project / "lib").mkdir(parents=True)
    (project / "android/app").mkdir(parents=True)
    review_assets.mkdir(parents=True)

    (project / "lib/main.dart").write_text(main_dart)
    (project / "android/app/build.gradle.kts").write_text('android { defaultConfig { applicationId = "com.example.focus" } }\n')
    (project / "android/app/src-main-placeholder").write_text("")
    (review_assets / "manifest.json").write_text(json.dumps({
        "app_name": display_name or appspec_name,
        "platforms": ["android"],
        "category": "productivity",
    }))
    app_lines = ["app:", "  template: timer_tracker"]
    if display_name:
        app_lines.insert(1, f"  display_name: {display_name}")
    appspec.write_text(
        "version: 1\n"
        f"name: {appspec_name}\n"
        + "\n".join(app_lines)
        + "\nacceptance:\n"
        "- opens to home screen\n"
    )
    apk.write_bytes(b"fake apk for dry-run hashing")
    return project, review_assets, appspec, apk


def run_acceptance(
    tmp_path: Path,
    main_dart: str,
    *,
    appspec_name: str = "Focus Timer",
    display_name: str | None = None,
) -> dict:
    project, review_assets, appspec, apk = write_project(
        tmp_path,
        main_dart=main_dart,
        appspec_name=appspec_name,
        display_name=display_name,
    )
    out = tmp_path / "out"
    result = subprocess.run(
        [
            "python3",
            str(ACCEPTANCE_PATH),
            "--project-dir",
            str(project),
            "--apk",
            str(apk),
            "--review-assets",
            str(review_assets),
            "--appspec",
            str(appspec),
            "--output-dir",
            str(out),
            "--dry-run",
        ],
        cwd=REPO_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2, (result.returncode, result.stdout, result.stderr)
    return json.loads((out / "acceptance_report.json").read_text())


def test_sample_outputs_include_five_first_screen_and_semantic_examples():
    acceptance = load_acceptance_module()
    samples = acceptance.acceptance_sample_outputs()
    assert len(samples) >= 5
    assert any(
        sample["runtime_startup_pass"] is True and sample["product_semantic_pass"] is False
        for sample in samples
    )
    for sample in samples:
        assert "runtime_startup_pass" in sample
        assert "product_semantic_pass" in sample
        assert "first_screen" in sample
        assert "visual_semantic_verdict" in sample


def test_dry_run_report_separates_startup_and_product_semantic_pass(tmp_path: Path):
    report = run_acceptance(
        tmp_path,
        """
import 'dart:async';
void main() {
  final title = 'Focus Timer';
  Timer.periodic(Duration(seconds: 1), (_) {});
}
void _startTimer() {}
void _pauseTimer() {}
void _resetTimer() {}
""",
    )
    assert report["runtime_startup_pass"] is False
    assert report["product_semantic_pass"] is False
    assert report["first_screen"]["screenshot_present"] is False
    assert report["visual_semantic_verdict"]["verdict"] == "fail"
    assert "first_screen_present" in report["visual_semantic_verdict"]["failed_checks"]
    assert len(report["sample_outputs"]) >= 5

    markdown = Path(report["output_dir"], "acceptance_report.md").read_text()
    assert "Runtime startup pass: False" in markdown
    assert "Product semantic pass: False" in markdown


def test_slugified_appspec_name_accepts_display_name_identity(tmp_path: Path):
    report = run_acceptance(
        tmp_path,
        """
import 'dart:async';
void main() {
  final title = 'Focus Timer';
  Timer.periodic(Duration(seconds: 1), (_) {});
}
void _startTimer() {}
void _pauseTimer() {}
void _resetTimer() {}
""",
        appspec_name="focus_timer",
        display_name="Focus Timer",
    )
    identity_check = next(
        check for check in report["consistency"]["checks"]
        if check["check"] == "appspec_identity_present_in_source"
    )
    assert identity_check["pass"] is True


def test_runtime_startup_can_pass_while_product_semantic_fails():
    acceptance = load_acceptance_module()
    verdict = acceptance.visual_semantic_verdict(
        runtime_startup_pass=True,
        consistency={"all_pass": True},
        first_screen={"screenshot_present": True, "screenshot_path": "first_screen.png", "app_in_foreground": True},
        source_text="""
void main() {
  const title = 'Flutter Demo Home Page';
  print('You have pushed the button');
}
""",
    )
    runtime_startup_pass = True
    product_semantic_pass = verdict["verdict"] == "pass"

    assert runtime_startup_pass is True
    assert product_semantic_pass is False
    assert "not_default_flutter_counter_app" in verdict["failed_checks"]


def test_default_flutter_page_fails_visual_semantic_verdict(tmp_path: Path):
    report = run_acceptance(
        tmp_path,
        """
void main() {
  const title = 'Flutter Demo Home Page';
  print('You have pushed the button');
}
""",
    )
    failed = report["visual_semantic_verdict"]["failed_checks"]
    assert "not_default_flutter_counter_app" in failed
    assert report["visual_semantic_verdict"]["verdict"] == "fail"


def test_prompt_leak_fails_visual_semantic_verdict(tmp_path: Path):
    report = run_acceptance(
        tmp_path,
        """
void main() {
  const title = 'Focus Timer';
  const leaked = 'SYSTEM PROMPT: build a timer';
}
""",
    )
    assert "no_prompt_leak" in report["visual_semantic_verdict"]["failed_checks"]


def test_empty_shell_fails_visual_semantic_verdict():
    acceptance = load_acceptance_module()
    verdict = acceptance.visual_semantic_verdict(
        runtime_startup_pass=True,
        consistency={"all_pass": True},
        first_screen={"screenshot_present": True, "screenshot_path": "first_screen.png", "app_in_foreground": True},
        source_text="void main() { runApp(Scaffold()); }",
    )
    assert verdict["verdict"] == "fail"
    assert "not_empty_shell" in verdict["failed_checks"]


def test_screenshot_mismatch_fails_visual_semantic_verdict():
    acceptance = load_acceptance_module()
    verdict = acceptance.visual_semantic_verdict(
        runtime_startup_pass=True,
        consistency={"all_pass": True},
        first_screen={"screenshot_present": True, "screenshot_path": "first_screen.png", "app_in_foreground": False},
        source_text="""
import 'dart:async';
void main() {
  final title = 'Focus Timer';
  Timer.periodic(Duration(seconds: 1), (_) {});
}
void _startTimer() {}
void _pauseTimer() {}
void _resetTimer() {}
""",
    )
    assert verdict["verdict"] == "fail"
    assert "first_screen_matches_app" in verdict["failed_checks"]
