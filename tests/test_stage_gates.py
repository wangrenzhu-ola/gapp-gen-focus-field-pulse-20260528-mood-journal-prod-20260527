"""Tests for stage_gates.py — Stage 2 gate verification."""

import importlib.util
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
STAGE_GATES_PATH = REPO_ROOT / "skills/flutter-app-generator/stage_gates.py"


def _load_stage_gates():
    spec = importlib.util.spec_from_file_location("stage_gates", STAGE_GATES_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def stage_gates():
    return _load_stage_gates()


@pytest.fixture
def clean_project(tmp_path):
    """Create a mock Flutter project with clean dart files."""
    project = tmp_path / "my_app"
    project.mkdir()
    # pubspec.yaml
    (project / "pubspec.yaml").write_text("name: my_app\n")
    # lib directory with clean dart files
    lib_dir = project / "lib"
    lib_dir.mkdir()
    (lib_dir / "main.dart").write_text(
        "import 'package:flutter/material.dart';\n"
        "\n"
        "void main() {\n"
        "  runApp(const MyApp());\n"
        "}\n"
        "\n"
        "class MyApp extends StatelessWidget {\n"
        "  const MyApp({super.key});\n"
        "\n"
        "  @override\n"
        "  Widget build(BuildContext context) {\n"
        "    return MaterialApp(\n"
        "      home: Scaffold(\n"
        "        appBar: AppBar(title: const Text('Hello')),\n"
        "        body: const Text('World'),\n"
        "      ),\n"
        "    );\n"
        "  }\n"
        "}\n"
    )
    (lib_dir / "utils.dart").write_text(
        "String formatName(String first, String last) {\n"
        "  return '$first $last';\n"
        "}\n"
    )
    return project


@pytest.fixture
def dirty_project(tmp_path):
    """Create a mock Flutter project with anti-pattern violations."""
    project = tmp_path / "dirty_app"
    project.mkdir()
    (project / "pubspec.yaml").write_text("name: dirty_app\n")
    lib_dir = project / "lib"
    lib_dir.mkdir()
    (lib_dir / "main.dart").write_text(
        "import 'package:flutter/material.dart';\n"
        "\n"
        "void main() {\n"
        "  runApp(const MyApp());\n"
        "}\n"
        "\n"
        "class MyApp extends StatelessWidget {\n"
        "  const MyApp({super.key});\n"
        "\n"
        "  @override\n"
        "  Widget build(BuildContext context) {\n"
        "    return MaterialApp(\n"
        "      home: Scaffold(\n"
        "        body: ElevatedButton(\n"
        "          onPressed: () {},\n"
        "          child: const Text('Click'),\n"
        "        ),\n"
        "      ),\n"
        "    );\n"
        "  }\n"
        "}\n"
    )
    (lib_dir / "debug_helper.dart").write_text(
        "// TODO: remove this before release\n"
        "void logSomething() {\n"
        "  print('debugging output');\n"
        "}\n"
    )
    return project


def _make_successful_subprocess_result():
    """Create a mock subprocess result for successful flutter commands."""
    result = MagicMock()
    result.returncode = 0
    result.stdout = "No issues found!"
    result.stderr = ""
    return result


def _make_failed_analyze_result():
    """Create a mock subprocess result for failed flutter analyze."""
    result = MagicMock()
    result.returncode = 1
    result.stdout = "error - Undefined name 'foo' - lib/main.dart:5:3"
    result.stderr = ""
    return result


def _make_failed_build_result():
    """Create a mock subprocess result for failed flutter build."""
    result = MagicMock()
    result.returncode = 1
    result.stdout = ""
    result.stderr = "FAILURE: Build failed with an exception."
    return result


class TestVerifyStage2HappyPath:
    """Happy path: project with clean dart files passes all checks."""

    def test_clean_project_passes(self, stage_gates, clean_project):
        """Clean project with successful flutter commands passes gate."""
        context = {
            "file_blueprint": ["lib/main.dart", "lib/utils.dart", "pubspec.yaml"]
        }
        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage2(clean_project, context)

        assert result.passed is True
        assert result.errors == []
        assert result.evidence["flutter_available"] is True

    def test_clean_project_with_empty_blueprint(self, stage_gates, clean_project):
        """Clean project with empty blueprint still passes."""
        context = {"file_blueprint": []}
        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage2(clean_project, context)

        assert result.passed is True
        assert result.errors == []


class TestVerifyStage2FlutterAnalyzeErrors:
    """Error path: flutter analyze returns errors."""

    def test_analyze_failure_fails_gate(self, stage_gates, clean_project):
        """Flutter analyze returning errors causes gate to fail."""
        context = {"file_blueprint": ["lib/main.dart", "pubspec.yaml"]}

        def mock_run(cmd, **kwargs):
            if "analyze" in cmd:
                return _make_failed_analyze_result()
            return _make_successful_subprocess_result()

        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", side_effect=mock_run):
            result = stage_gates.verify_stage2(clean_project, context)

        assert result.passed is False
        assert any("flutter analyze failed" in e for e in result.errors)
        assert "Undefined name" in result.errors[0]

    def test_build_failure_fails_gate(self, stage_gates, clean_project):
        """Flutter build failure causes gate to fail."""
        context = {"file_blueprint": ["lib/main.dart", "pubspec.yaml"]}

        def mock_run(cmd, **kwargs):
            if "build" in cmd:
                return _make_failed_build_result()
            return _make_successful_subprocess_result()

        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", side_effect=mock_run):
            result = stage_gates.verify_stage2(clean_project, context)

        assert result.passed is False
        assert any("flutter build apk --release failed" in e for e in result.errors)


class TestVerifyStage2AntiPatterns:
    """Error path: dart file with anti-patterns fails gate."""

    def test_empty_on_pressed_fails(self, stage_gates, dirty_project):
        """Empty onPressed handler causes gate to fail."""
        context = {"file_blueprint": ["lib/main.dart", "pubspec.yaml"]}

        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage2(dirty_project, context)

        assert result.passed is False
        assert any("empty onPressed handler" in e for e in result.errors)
        # Should also catch TODO and print
        assert any("TODO comment" in e for e in result.errors)
        assert any("debug print statement" in e for e in result.errors)

    def test_anti_pattern_reports_file_and_line(self, stage_gates, dirty_project):
        """Anti-pattern errors include file path and line number."""
        context = {"file_blueprint": ["lib/main.dart", "pubspec.yaml"]}

        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage2(dirty_project, context)

        # Check that error messages contain file references
        on_pressed_errors = [e for e in result.errors if "empty onPressed handler" in e]
        assert len(on_pressed_errors) == 1
        assert "lib/main.dart" in on_pressed_errors[0]
        assert "line 15" in on_pressed_errors[0]


class TestVerifyStage2MissingBlueprint:
    """Error path: files from blueprint missing."""

    def test_missing_files_fails_gate(self, stage_gates, clean_project):
        """Missing blueprint files causes gate to fail with missing file list."""
        context = {
            "file_blueprint": [
                "lib/main.dart",
                "lib/screens/home.dart",
                "lib/models/user.dart",
                "lib/services/api.dart",
            ]
        }

        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage2(clean_project, context)

        assert result.passed is False
        missing_errors = [e for e in result.errors if "missing" in e]
        assert len(missing_errors) == 1
        assert "3 file(s)" in missing_errors[0]
        assert "lib/screens/home.dart" in missing_errors[0]
        assert "lib/models/user.dart" in missing_errors[0]
        assert "lib/services/api.dart" in missing_errors[0]

    def test_evidence_contains_missing_list(self, stage_gates, clean_project):
        """Evidence dict contains list of missing files."""
        context = {
            "file_blueprint": [
                "lib/main.dart",
                "lib/widgets/custom.dart",
            ]
        }

        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage2(clean_project, context)

        assert result.evidence["missing_files"] == ["lib/widgets/custom.dart"]


class TestVerifyStage2FlutterNotFound:
    """Edge case: flutter command not found."""

    def test_flutter_not_available(self, stage_gates, clean_project):
        """Missing flutter SDK immediately fails with clear error."""
        context = {"file_blueprint": ["lib/main.dart"]}

        with patch("shutil.which", return_value=None):
            result = stage_gates.verify_stage2(clean_project, context)

        assert result.passed is False
        assert "flutter SDK not available" in result.errors
        assert result.evidence["flutter_available"] is False

    def test_flutter_not_available_skips_other_checks(self, stage_gates, clean_project):
        """When flutter is missing, no other checks are attempted."""
        context = {"file_blueprint": ["lib/nonexistent.dart"]}

        with patch("shutil.which", return_value=None):
            result = stage_gates.verify_stage2(clean_project, context)

        # Only the flutter SDK error should be present
        assert len(result.errors) == 1
        assert "flutter SDK not available" in result.errors[0]


class TestScanAntiPatterns:
    """Tests for the scan_anti_patterns helper function."""

    def test_clean_project_no_hits(self, stage_gates, clean_project):
        """Clean project returns empty anti-pattern list."""
        results = stage_gates.scan_anti_patterns(clean_project)
        assert results == []

    def test_dirty_project_finds_patterns(self, stage_gates, dirty_project):
        """Dirty project returns all expected anti-pattern hits."""
        results = stage_gates.scan_anti_patterns(dirty_project)

        patterns_found = {r["pattern"] for r in results}
        assert "empty onPressed handler" in patterns_found
        assert "TODO comment" in patterns_found
        assert "debug print statement (use debugPrint)" in patterns_found

    def test_result_structure(self, stage_gates, dirty_project):
        """Each result has the expected keys: file, line, pattern, match."""
        results = stage_gates.scan_anti_patterns(dirty_project)
        assert len(results) > 0
        for hit in results:
            assert "file" in hit
            assert "line" in hit
            assert "pattern" in hit
            assert "match" in hit
            assert isinstance(hit["line"], int)
            assert hit["line"] > 0

    def test_no_lib_dir_returns_empty(self, stage_gates, tmp_path):
        """Project without lib/ directory returns empty list."""
        project = tmp_path / "no_lib"
        project.mkdir()
        results = stage_gates.scan_anti_patterns(project)
        assert results == []

    def test_debug_print_not_flagged(self, stage_gates, tmp_path):
        """debugPrint should NOT be flagged by the print pattern."""
        project = tmp_path / "debug_app"
        project.mkdir()
        lib_dir = project / "lib"
        lib_dir.mkdir()
        (lib_dir / "main.dart").write_text(
            "void main() {\n"
            "  debugPrint('this is fine');\n"
            "}\n"
        )
        results = stage_gates.scan_anti_patterns(project)
        assert results == []


class TestGateResult:
    """Tests for the GateResult dataclass."""

    def test_default_fields(self, stage_gates):
        """GateResult defaults are empty lists/dict."""
        result = stage_gates.GateResult(passed=True)
        assert result.passed is True
        assert result.errors == []
        assert result.warnings == []
        assert result.evidence == {}

    def test_fields_set(self, stage_gates):
        """GateResult stores provided values."""
        result = stage_gates.GateResult(
            passed=False,
            errors=["error1"],
            warnings=["warn1"],
            evidence={"key": "value"},
        )
        assert result.passed is False
        assert result.errors == ["error1"]
        assert result.warnings == ["warn1"]
        assert result.evidence == {"key": "value"}


# ---------------------------------------------------------------------------
# Stage 3: Design Polish Gate Tests (U5)
# ---------------------------------------------------------------------------

@pytest.fixture
def polished_project(tmp_path):
    """Project with CustomPainter, animations, and proper theming."""
    project = tmp_path / "polished_app"
    project.mkdir()
    lib_dir = project / "lib"
    screens_dir = lib_dir / "screens"
    screens_dir.mkdir(parents=True)
    (screens_dir / "home_screen.dart").write_text(
        "class HomeBgPainter extends CustomPainter {\n"
        "  @override void paint(Canvas canvas, Size size) {}\n"
        "  @override bool shouldRepaint(covariant CustomPainter old) => false;\n"
        "}\n"
        "class HomeScreen extends StatefulWidget {\n"
        "  late AnimationController _controller;\n"
        "}\n"
    )
    (screens_dir / "settings_screen.dart").write_text(
        "Widget build(BuildContext context) {\n"
        "  return CustomPaint(\n"
        "    painter: SettingsBgPainter(),\n"
        "    child: Scaffold(\n"
        "      backgroundColor: Theme.of(context).colorScheme.background,\n"
        "    ),\n"
        "  );\n"
        "}\n"
    )
    return project


@pytest.fixture
def unpolished_project(tmp_path):
    """Project missing CustomPainter and using Colors.white."""
    project = tmp_path / "unpolished_app"
    project.mkdir()
    lib_dir = project / "lib"
    screens_dir = lib_dir / "screens"
    screens_dir.mkdir(parents=True)
    (screens_dir / "home_screen.dart").write_text(
        "class HomeScreen extends StatelessWidget {\n"
        "  Widget build(BuildContext context) {\n"
        "    return Scaffold(\n"
        "      backgroundColor: Colors.white,\n"
        "      body: Center(child: Text('Home')),\n"
        "    );\n"
        "  }\n"
        "}\n"
    )
    (screens_dir / "detail_screen.dart").write_text(
        "class DetailScreen extends StatelessWidget {\n"
        "  Widget build(BuildContext context) {\n"
        "    return Scaffold(\n"
        "      backgroundColor: Colors.white,\n"
        "      body: Center(child: Text('Detail')),\n"
        "    );\n"
        "  }\n"
        "}\n"
    )
    (screens_dir / "settings_screen.dart").write_text(
        "class SettingsScreen extends StatelessWidget {\n"
        "  Widget build(BuildContext context) {\n"
        "    return Scaffold(body: Text('Settings'));\n"
        "  }\n"
        "}\n"
    )
    return project


class TestVerifyStage3HappyPath:
    def test_polished_project_passes(self, stage_gates, polished_project):
        result = stage_gates.verify_stage3(polished_project, {})
        assert result.passed is True
        assert result.errors == []
        assert result.evidence["has_animation_controller"] is True

    def test_evidence_contains_screen_count(self, stage_gates, polished_project):
        result = stage_gates.verify_stage3(polished_project, {})
        assert result.evidence["screen_file_count"] == 2


class TestVerifyStage3Failures:
    def test_missing_custom_painter_fails(self, stage_gates, unpolished_project):
        result = stage_gates.verify_stage3(unpolished_project, {})
        assert result.passed is False
        assert any("CustomPainter" in e for e in result.errors)

    def test_white_background_fails(self, stage_gates, unpolished_project):
        result = stage_gates.verify_stage3(unpolished_project, {})
        assert result.passed is False
        assert any("Colors.white" in e for e in result.errors)

    def test_no_animation_controller_fails(self, stage_gates, unpolished_project):
        result = stage_gates.verify_stage3(unpolished_project, {})
        assert result.passed is False
        assert any("AnimationController" in e for e in result.errors)

    def test_reports_which_pages_lack_painter(self, stage_gates, unpolished_project):
        result = stage_gates.verify_stage3(unpolished_project, {})
        painter_errors = [e for e in result.errors if "CustomPainter" in e]
        assert "3/3" in painter_errors[0]


# ---------------------------------------------------------------------------
# Stage 4: Integration Review Gate Tests (U6)
# ---------------------------------------------------------------------------

@pytest.fixture
def complete_project(tmp_path):
    """Project with >=10 dart files and no anti-patterns."""
    project = tmp_path / "complete_app"
    project.mkdir()
    lib_dir = project / "lib"
    lib_dir.mkdir()
    for i in range(12):
        (lib_dir / "file_{:02d}.dart".format(i)).write_text(
            "class File{} {{\n  void run() {{}}\n}}\n".format(i)
        )
    screens_dir = lib_dir / "screens"
    screens_dir.mkdir()
    (screens_dir / "home_screen.dart").write_text("class HomeScreen {}\n")
    (screens_dir / "settings_screen.dart").write_text("class SettingsScreen {}\n")
    return project


@pytest.fixture
def incomplete_project(tmp_path):
    """Project with only 5 dart files."""
    project = tmp_path / "small_app"
    project.mkdir()
    lib_dir = project / "lib"
    lib_dir.mkdir()
    for i in range(5):
        (lib_dir / "file_{}.dart".format(i)).write_text(
            "class File{} {{}}\n".format(i)
        )
    return project


class TestVerifyStage4HappyPath:
    def test_complete_project_passes(self, stage_gates, complete_project):
        context = {"min_dart_files": 10, "appspec_pages": []}
        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage4(complete_project, context)

        assert result.passed is True
        assert result.evidence["dart_file_count"] >= 10

    def test_writes_review_report(self, stage_gates, complete_project):
        context = {"min_dart_files": 10}
        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            stage_gates.verify_stage4(complete_project, context)

        import json
        report_path = complete_project / "review_report.json"
        assert report_path.exists()
        report = json.loads(report_path.read_text())
        assert report["verdict"] == "PASS"
        assert report["schema_version"] == "gapp-review-report.v1"


class TestVerifyStage4Failures:
    def test_too_few_dart_files_blocks(self, stage_gates, incomplete_project):
        context = {"min_dart_files": 10}
        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage4(incomplete_project, context)

        assert result.passed is False
        assert any("5 .dart files" in e for e in result.errors)
        assert result.evidence["dart_file_count"] == 5

    def test_flutter_unavailable_skips_compile_with_warning(self, stage_gates, complete_project):
        context = {"min_dart_files": 10}
        with patch("shutil.which", return_value=None):
            result = stage_gates.verify_stage4(complete_project, context)

        assert result.passed is True
        assert any("flutter SDK not available" in w for w in result.warnings)

    def test_page_route_coverage_warning(self, stage_gates, complete_project):
        context = {
            "min_dart_files": 10,
            "appspec_pages": [
                {"id": "home"},
                {"id": "nonexistent_page"},
            ],
        }
        with patch("shutil.which", return_value="/usr/bin/flutter"), \
             patch("subprocess.run", return_value=_make_successful_subprocess_result()):
            result = stage_gates.verify_stage4(complete_project, context)

        assert result.passed is True
        assert any("nonexistent_page" in w for w in result.warnings)


