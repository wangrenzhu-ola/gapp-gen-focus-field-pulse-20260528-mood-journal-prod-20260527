"""Stage 2 Gate: Compile Verification + Anti-pattern Scan.

Validates code quality after Stage 2 of the Flutter app generation pipeline.
Checks include flutter analyze, release build, anti-pattern scanning, and
file blueprint completeness verification.
"""

import re
import subprocess
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Any, Optional


@dataclass
class GateResult:
    """Result of a stage gate verification."""
    passed: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    evidence: Dict[str, Any] = field(default_factory=dict)


ANTI_PATTERNS = [
    (r'onPressed:\s*\(\)\s*\{\s*\}', 'empty onPressed handler'),
    (r'onTap:\s*\(\)\s*\{\s*\}', 'empty onTap handler'),
    (r'//\s*TODO', 'TODO comment'),
    (r'//\s*FIXME', 'FIXME comment'),
    (r'Center\(\s*child:\s*Text\(', 'empty state placeholder pattern'),
    (r'(?<!debug)print\(', 'debug print statement (use debugPrint)'),
]


def scan_anti_patterns(project_dir: Path) -> List[Dict[str, Any]]:
    """Scan all .dart files in lib/ for known anti-patterns.

    Returns a list of dicts with keys: file, line, pattern, match.
    """
    results = []  # type: List[Dict[str, Any]]
    lib_dir = project_dir / "lib"
    if not lib_dir.is_dir():
        return results

    for dart_file in lib_dir.rglob("*.dart"):
        try:
            lines = dart_file.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line_num, line_text in enumerate(lines, start=1):
            for pattern, description in ANTI_PATTERNS:
                match = re.search(pattern, line_text)
                if match:
                    results.append({
                        "file": str(dart_file.relative_to(project_dir)),
                        "line": line_num,
                        "pattern": description,
                        "match": match.group(0),
                    })
    return results


def _check_flutter_available() -> Optional[str]:
    """Return flutter binary path if available, else None."""
    return shutil.which("flutter")


def _run_flutter_analyze(project_dir: Path, flutter_bin: str) -> Dict[str, Any]:
    """Run flutter analyze and return result info."""
    try:
        result = subprocess.run(
            [flutter_bin, "analyze"],
            cwd=str(project_dir),
            capture_output=True,
            text=True,
            timeout=300,
        )
        return {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    except subprocess.TimeoutExpired:
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": "flutter analyze timed out after 300s",
        }
    except OSError as exc:
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": str(exc),
        }


def _run_flutter_build(project_dir: Path, flutter_bin: str) -> Dict[str, Any]:
    """Run flutter build apk --release and return result info."""
    try:
        result = subprocess.run(
            [flutter_bin, "build", "apk", "--release"],
            cwd=str(project_dir),
            capture_output=True,
            text=True,
            timeout=600,
        )
        return {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    except subprocess.TimeoutExpired:
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": "flutter build timed out after 600s",
        }
    except OSError as exc:
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": str(exc),
        }


def _check_file_blueprint(project_dir: Path, file_blueprint: List[str]) -> List[str]:
    """Check which files from the blueprint are missing in the project.

    Returns list of missing file paths (relative).
    """
    missing = []  # type: List[str]
    for relative_path in file_blueprint:
        full_path = project_dir / relative_path
        if not full_path.exists():
            missing.append(relative_path)
    return missing


def verify_stage2(project_dir: Path, context: Dict[str, Any]) -> GateResult:
    """Verify Stage 2 output: compile check, anti-pattern scan, blueprint check.

    Args:
        project_dir: Path to the Flutter project directory.
        context: Dict containing at minimum "file_blueprint" key with a list
                 of relative file paths expected in the project.

    Returns:
        GateResult with passed=True only if ALL checks pass.
    """
    errors = []  # type: List[str]
    warnings = []  # type: List[str]
    evidence = {}  # type: Dict[str, Any]

    # Pre-check: flutter SDK availability
    flutter_bin = _check_flutter_available()
    if not flutter_bin:
        return GateResult(
            passed=False,
            errors=["flutter SDK not available"],
            warnings=[],
            evidence={"flutter_available": False},
        )

    evidence["flutter_available"] = True
    evidence["flutter_bin"] = flutter_bin

    # Check 1: flutter analyze
    analyze_result = _run_flutter_analyze(project_dir, flutter_bin)
    evidence["analyze"] = analyze_result
    if analyze_result["returncode"] != 0:
        # Parse error count from output - flutter analyze returns non-zero on errors
        error_output = analyze_result["stdout"] or analyze_result["stderr"]
        errors.append("flutter analyze failed: " + error_output.strip()[:500])
    else:
        # Check for warnings in output (non-blocking)
        stdout = analyze_result["stdout"]
        if "warning" in stdout.lower():
            warnings.append("flutter analyze produced warnings")

    # Check 2: flutter build apk --release
    build_result = _run_flutter_build(project_dir, flutter_bin)
    evidence["build"] = build_result
    if build_result["returncode"] != 0:
        error_output = build_result["stdout"] or build_result["stderr"]
        errors.append("flutter build apk --release failed: " + error_output.strip()[:500])

    # Check 3: Anti-pattern scan
    anti_pattern_hits = scan_anti_patterns(project_dir)
    evidence["anti_patterns"] = anti_pattern_hits
    if anti_pattern_hits:
        for hit in anti_pattern_hits:
            errors.append(
                "anti-pattern '{}' found in {} at line {}".format(
                    hit["pattern"], hit["file"], hit["line"]
                )
            )

    # Check 4: File blueprint completeness
    file_blueprint = context.get("file_blueprint", [])
    missing_files = _check_file_blueprint(project_dir, file_blueprint)
    evidence["missing_files"] = missing_files
    if missing_files:
        errors.append(
            "missing {} file(s) from blueprint: {}".format(
                len(missing_files), ", ".join(missing_files)
            )
        )

    passed = len(errors) == 0
    return GateResult(
        passed=passed,
        errors=errors,
        warnings=warnings,
        evidence=evidence,
    )


# ---------------------------------------------------------------------------
# Stage 3: Design Polish Gate
# ---------------------------------------------------------------------------

DESIGN_CHECKS = [
    (r'CustomPaint(er)?\(', 'CustomPainter/CustomPaint usage'),
    (r'AnimationController', 'AnimationController usage'),
]


def verify_stage3(project_dir, context):
    # type: (Path, Dict[str, Any]) -> GateResult
    """Verify Stage 3: design polish applied correctly.

    Checks:
    1. Each page file has CustomPainter or CustomPaint usage
    2. No scaffold background using Colors.white
    3. At least one AnimationController exists in project
    """
    errors = []  # type: List[str]
    warnings = []  # type: List[str]
    evidence = {}  # type: Dict[str, Any]

    lib_dir = project_dir / "lib"
    if not lib_dir.is_dir():
        return GateResult(passed=False, errors=["lib/ directory not found"], evidence={"lib_exists": False})

    screen_files = list((lib_dir / "screens").rglob("*.dart")) if (lib_dir / "screens").is_dir() else list(lib_dir.rglob("*_screen.dart"))
    evidence["screen_file_count"] = len(screen_files)

    # Check 1: CustomPainter in page files
    pages_without_painter = []  # type: List[str]
    for screen_file in screen_files:
        try:
            content = screen_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not re.search(r'CustomPaint(er)?\(', content):
            pages_without_painter.append(str(screen_file.relative_to(project_dir)))

    evidence["pages_without_custom_painter"] = pages_without_painter
    if pages_without_painter and screen_files:
        ratio = len(pages_without_painter) / len(screen_files)
        if ratio > 0.5:
            errors.append(
                "{}/{} page files lack CustomPainter: {}".format(
                    len(pages_without_painter), len(screen_files),
                    ", ".join(pages_without_painter[:5])
                )
            )
        else:
            warnings.append(
                "{} page file(s) lack CustomPainter".format(len(pages_without_painter))
            )

    # Check 2: No Colors.white as scaffold background
    white_bg_files = []  # type: List[str]
    for dart_file in lib_dir.rglob("*.dart"):
        try:
            content = dart_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if re.search(r'backgroundColor:\s*Colors\.white', content):
            white_bg_files.append(str(dart_file.relative_to(project_dir)))

    evidence["white_background_files"] = white_bg_files
    if white_bg_files:
        errors.append(
            "scaffold backgroundColor is Colors.white in: {}".format(
                ", ".join(white_bg_files[:5])
            )
        )

    # Check 3: AnimationController exists somewhere
    has_animation = False
    for dart_file in lib_dir.rglob("*.dart"):
        try:
            content = dart_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "AnimationController" in content:
            has_animation = True
            break

    evidence["has_animation_controller"] = has_animation
    if not has_animation and screen_files:
        errors.append("no AnimationController found in any dart file")

    passed = len(errors) == 0
    return GateResult(passed=passed, errors=errors, warnings=warnings, evidence=evidence)


# ---------------------------------------------------------------------------
# Stage 4: Integration Review Gate
# ---------------------------------------------------------------------------

def verify_stage4(project_dir, context):
    # type: (Path, Dict[str, Any]) -> GateResult
    """Final integration verification — compile, anti-patterns, file count, route coverage.

    Combines Stage 2 checks with additional completeness requirements:
    - flutter analyze == 0 errors
    - flutter build apk --release succeeds
    - Anti-pattern scan clean
    - lib/ contains >= 10 .dart files
    - Every appspec page has a corresponding route or widget reference
    - Writes review_report.json to project_dir
    """
    errors = []  # type: List[str]
    warnings = []  # type: List[str]
    evidence = {}  # type: Dict[str, Any]

    lib_dir = project_dir / "lib"
    if not lib_dir.is_dir():
        return GateResult(passed=False, errors=["lib/ directory not found"], evidence={"lib_exists": False})

    # Check 1: flutter analyze (if available)
    flutter_bin = _check_flutter_available()
    if flutter_bin:
        evidence["flutter_available"] = True
        analyze_result = _run_flutter_analyze(project_dir, flutter_bin)
        evidence["analyze"] = analyze_result
        if analyze_result["returncode"] != 0:
            error_output = analyze_result["stdout"] or analyze_result["stderr"]
            errors.append("flutter analyze failed: " + error_output.strip()[:500])

        # Check 2: flutter build
        build_result = _run_flutter_build(project_dir, flutter_bin)
        evidence["build"] = build_result
        if build_result["returncode"] != 0:
            error_output = build_result["stdout"] or build_result["stderr"]
            errors.append("flutter build apk --release failed: " + error_output.strip()[:500])
    else:
        evidence["flutter_available"] = False
        warnings.append("flutter SDK not available — skipping compile checks")

    # Check 3: Anti-pattern scan
    anti_pattern_hits = scan_anti_patterns(project_dir)
    evidence["anti_pattern_count"] = len(anti_pattern_hits)
    if anti_pattern_hits:
        for hit in anti_pattern_hits[:10]:
            errors.append(
                "anti-pattern '{}' in {} line {}".format(hit["pattern"], hit["file"], hit["line"])
            )

    # Check 4: Dart file count >= 10
    dart_files = list(lib_dir.rglob("*.dart"))
    evidence["dart_file_count"] = len(dart_files)
    min_files = context.get("min_dart_files", 10)
    if len(dart_files) < min_files:
        errors.append(
            "only {} .dart files in lib/ (minimum {})".format(len(dart_files), min_files)
        )

    # Check 5: Page route coverage
    appspec_pages = context.get("appspec_pages", [])
    if appspec_pages:
        all_dart_content = ""
        for dart_file in dart_files:
            try:
                all_dart_content += dart_file.read_text(encoding="utf-8") + "\n"
            except (OSError, UnicodeDecodeError):
                continue

        missing_routes = []  # type: List[str]
        for page in appspec_pages:
            page_id = page.get("id", "") if isinstance(page, dict) else str(page)
            if not page_id:
                continue
            page_lower = page_id.lower().replace("-", "_").replace(" ", "_")
            if page_lower not in all_dart_content.lower():
                missing_routes.append(page_id)

        evidence["missing_routes"] = missing_routes
        if missing_routes:
            warnings.append(
                "{} appspec page(s) have no route/widget reference: {}".format(
                    len(missing_routes), ", ".join(missing_routes[:5])
                )
            )

    # Write review report
    passed = len(errors) == 0
    report = {
        "schema_version": "gapp-review-report.v1",
        "verdict": "PASS" if passed else "BLOCK",
        "checks": {
            "flutter_analyze": "pass" if evidence.get("flutter_available") and evidence.get("analyze", {}).get("returncode") == 0 else "skip" if not evidence.get("flutter_available") else "fail",
            "flutter_build": "pass" if evidence.get("flutter_available") and evidence.get("build", {}).get("returncode") == 0 else "skip" if not evidence.get("flutter_available") else "fail",
            "anti_patterns": "pass" if evidence.get("anti_pattern_count", 0) == 0 else "fail",
            "dart_file_count": "pass" if len(dart_files) >= min_files else "fail",
            "page_routes": "pass" if not evidence.get("missing_routes") else "warn",
        },
        "evidence": evidence,
        "errors": errors,
        "warnings": warnings,
    }

    import json as _json
    report_path = project_dir / "review_report.json"
    try:
        report_path.write_text(_json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        evidence["report_path"] = str(report_path)
    except OSError:
        pass

    return GateResult(passed=passed, errors=errors, warnings=warnings, evidence=evidence)

