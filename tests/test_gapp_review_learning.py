#!/usr/bin/env python3
"""Regression tests for SG-7 /gapp review LearningLoop entrypoint."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP = REPO_ROOT / "bin" / "gapp"


def make_source_repo(root: Path) -> Path:
    repo = root / "source_repo"
    (repo / "lib").mkdir(parents=True)
    (repo / "test").mkdir()
    (repo / "lib" / "main.dart").write_text(
        """
import 'package:flutter/material.dart';
void main() => runApp(const DemoApp());
class DemoApp extends StatelessWidget { const DemoApp({super.key}); @override Widget build(BuildContext context) => const Text('Focus timer deep work'); }
""".strip(),
        encoding="utf-8",
    )
    (repo / "test" / "widget_test.dart").write_text("void main() {}\n", encoding="utf-8")
    (repo / "appspec.yaml").write_text("name: Focus Timer\nfeatures:\n  - deep work\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "baseline"], cwd=repo, check=True)
    return repo


def test_gapp_review_entrypoint_emits_learning_artifacts():
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        repo = make_source_repo(root)
        out = root / "learning"
        completed = subprocess.run(
            [str(GAPP), "review", "--repo", str(repo), "--out-dir", str(out), "--json"],
            cwd=REPO_ROOT,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        result = json.loads(completed.stdout)
        assert result["status"] == "pass"
        assert result["report"].endswith("repo_learning_report.json")
        assert result["summary"].endswith("repo_learning_summary.md")
        report = json.loads(Path(result["report"]).read_text(encoding="utf-8"))
        assert report["review_surface"]["entrypoint"] == "gapp review"
        assert report["review_surface"]["source_repo_policy"] == "private_default_or_local_path"
        assert Path(result["summary"]).exists()


def test_gapp_dashdash_review_alias_and_missing_repo_diagnostic():
    with tempfile.TemporaryDirectory() as raw:
        missing = Path(raw) / "missing"
        completed = subprocess.run(
            [str(GAPP), "--review", str(missing), "--json"],
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        assert completed.returncode == 2
        assert "review source repo does not exist" in completed.stderr


if __name__ == "__main__":
    test_gapp_review_entrypoint_emits_learning_artifacts()
    test_gapp_dashdash_review_alias_and_missing_repo_diagnostic()
    print("PASS: gapp review learning tests")
