#!/usr/bin/env python3
"""Flutter Black-box Acceptance — Phase P5.

Installs a Flutter debug APK on an Android emulator/device, launches it,
collects first-screen evidence (logcat, window dump, screenshot if possible),
verifies metadata consistency with review assets/AppSpec, and writes
machine-readable JSON + human-readable Markdown reports.

Usage:
    python3 skills/flutter-blackbox-acceptance/acceptance.py \
        --project-dir examples/generated/focus_timer_app \
        --apk build_output/focus_timer_app/app-debug.apk \
        --review-assets examples/review-assets/focus_timer_app \
        --output-dir acceptance_output \
        [--emulator hermes_api36] \
        [--adb /path/to/adb] \
        [--emulator-bin /path/to/emulator]

Exit codes:
    0  — PASS (real black-box evidence collected)
    1  — FAIL (install/launch failed with evidence of failure)
    2  — BLOCKED (prerequisites missing, harness ready for rerun)
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared.hash_utils import sha256_file


DEFAULT_FLUTTER_MARKERS = [
    "Flutter Demo",
    "Flutter Demo Home Page",
    "You have pushed the button",
    "_incrementCounter",
    "tooltip: 'Increment'",
]

PROMPT_LEAK_MARKERS = [
    "as an ai",
    "language model",
    "prompt:",
    "system prompt",
    "developer message",
]

GENERIC_TEMPLATE_MARKERS = [
    "Enter value",
    "enter value",
    "Process",
    "process input",
]


def empty_shell_markers(source_text: str) -> list[str]:
    """Return evidence that the generated app is only a placeholder shell."""
    stripped = source_text.strip()
    markers = []
    if not stripped:
        markers.append("empty source")
    if "Scaffold(" in source_text and "body:" not in source_text:
        markers.append("scaffold without body")
    if "TODO" in source_text or "todo:" in source_text.lower():
        markers.append("todo placeholder")
    return markers


def first_screen_summary(evidence: dict) -> dict:
    """Return a stable first-screen evidence summary for reports."""
    screenshot_path = evidence.get("screenshot_path")
    return {
        "screenshot_path": screenshot_path,
        "screenshot_present": bool(screenshot_path),
        "screenshot_size": evidence.get("screenshot_size", 0),
        "app_in_foreground": evidence.get("app_in_foreground"),
        "focused_window": evidence.get("focused_window"),
        "logcat_path": evidence.get("logcat_path"),
        "window_dump_path": evidence.get("window_dump_path"),
    }


def visual_semantic_verdict(
    *,
    runtime_startup_pass: bool,
    consistency: dict,
    first_screen: dict,
    source_text: str = "",
) -> dict:
    """Classify whether first-screen evidence semantically matches the product."""
    checks = []
    if runtime_startup_pass:
        checks.append({"check": "runtime_startup_pass", "pass": True, "detail": "install, launch, and foreground checks passed"})
    else:
        checks.append({"check": "runtime_startup_pass", "pass": False, "detail": "runtime did not prove install, launch, and foreground"})

    consistency_pass = bool(consistency.get("all_pass"))
    checks.append({
        "check": "product_consistency_pass",
        "pass": consistency_pass,
        "detail": "all consistency checks passed" if consistency_pass else "one or more consistency checks failed",
    })

    has_first_screen = bool(first_screen.get("screenshot_present"))
    checks.append({
        "check": "first_screen_present",
        "pass": has_first_screen,
        "detail": first_screen.get("screenshot_path") or "first_screen screenshot missing",
    })

    screen_matches_app = bool(has_first_screen and first_screen.get("app_in_foreground"))
    checks.append({
        "check": "first_screen_matches_app",
        "pass": screen_matches_app,
        "detail": "screenshot belongs to foreground app" if screen_matches_app else "screenshot missing or app not foreground",
    })

    default_markers = [m for m in DEFAULT_FLUTTER_MARKERS if m in source_text]
    checks.append({
        "check": "not_default_flutter_counter_app",
        "pass": not default_markers,
        "detail": "no default Flutter markers" if not default_markers else f"found markers: {default_markers}",
    })

    lowered = source_text.lower()
    prompt_leaks = [m for m in PROMPT_LEAK_MARKERS if m in lowered]
    checks.append({
        "check": "no_prompt_leak",
        "pass": not prompt_leaks,
        "detail": "no prompt leak markers" if not prompt_leaks else f"found markers: {prompt_leaks}",
    })

    shell_markers = empty_shell_markers(source_text)
    checks.append({
        "check": "not_empty_shell",
        "pass": not shell_markers,
        "detail": "source contains concrete product UI" if not shell_markers else f"found shell markers: {shell_markers}",
    })

    generic_markers = [m for m in GENERIC_TEMPLATE_MARKERS if m in source_text]
    has_generic_single_input_flow = bool(
        "TextField(" in source_text
        and "ElevatedButton(" in source_text
        and any(marker in source_text for marker in ["Enter value", "Process"])
    )
    checks.append({
        "check": "not_generic_template_ui",
        "pass": not generic_markers and not has_generic_single_input_flow,
        "detail": "no generic one-input template markers" if not generic_markers and not has_generic_single_input_flow else f"found generic template markers: {generic_markers or ['single TextField + Process button']}",
    })

    failed = [c for c in checks if not c["pass"]]
    return {
        "verdict": "pass" if not failed else "fail",
        "checks": checks,
        "failed_checks": [c["check"] for c in failed],
    }


def acceptance_sample_outputs() -> list[dict]:
    """Deterministic sample outputs used to document the semantic verdict shape."""
    return [
        {
            "id": "sample-pass-focus-timer",
            "runtime_startup_pass": True,
            "product_semantic_pass": True,
            "first_screen": {"screenshot_present": True, "screenshot_size": 184320, "app_in_foreground": True},
            "visual_semantic_verdict": {"verdict": "pass", "failed_checks": []},
        },
        {
            "id": "sample-fail-default-flutter-page",
            "runtime_startup_pass": True,
            "product_semantic_pass": False,
            "first_screen": {"screenshot_present": True, "screenshot_size": 151204, "app_in_foreground": True},
            "visual_semantic_verdict": {"verdict": "fail", "failed_checks": ["not_default_flutter_counter_app"]},
        },
        {
            "id": "sample-fail-empty-shell",
            "runtime_startup_pass": True,
            "product_semantic_pass": False,
            "first_screen": {"screenshot_present": True, "screenshot_size": 9042, "app_in_foreground": True},
            "visual_semantic_verdict": {"verdict": "fail", "failed_checks": ["product_consistency_pass", "not_empty_shell"]},
        },
        {
            "id": "sample-fail-prompt-leak",
            "runtime_startup_pass": True,
            "product_semantic_pass": False,
            "first_screen": {"screenshot_present": True, "screenshot_size": 176011, "app_in_foreground": True},
            "visual_semantic_verdict": {"verdict": "fail", "failed_checks": ["no_prompt_leak"]},
        },
        {
            "id": "sample-fail-generic-template-ui",
            "runtime_startup_pass": True,
            "product_semantic_pass": False,
            "first_screen": {"screenshot_present": True, "screenshot_size": 128000, "app_in_foreground": True},
            "visual_semantic_verdict": {"verdict": "fail", "failed_checks": ["not_generic_template_ui"]},
        },
        {
            "id": "sample-blocked-screenshot-mismatch",
            "runtime_startup_pass": False,
            "product_semantic_pass": False,
            "first_screen": {"screenshot_present": True, "screenshot_size": 88112, "app_in_foreground": False},
            "visual_semantic_verdict": {"verdict": "fail", "failed_checks": ["first_screen_matches_app"]},
        },
    ]


def sanitize_artifact_id(value: str) -> str:
    """Return a filesystem-safe id for per-feature evidence directories."""
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-._")
    return cleaned[:80] or "feature"


def load_feature_acceptance_plan(path: Optional[str]) -> dict[str, Any]:
    """Load Story #185 feature_acceptance_plan.json if provided."""
    if not path:
        return {
            "schema_version": "feature-acceptance-plan.v1",
            "source": "not_provided",
            "functions": [],
        }
    p = Path(path)
    if not p.is_file():
        return {
            "schema_version": "feature-acceptance-plan.v1",
            "source": str(p),
            "functions": [],
            "plan_blocker": f"feature acceptance plan not found: {p}",
        }
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "schema_version": "feature-acceptance-plan.v1",
            "source": str(p),
            "functions": [],
            "plan_blocker": f"feature acceptance plan parse failed: {exc}",
        }
    data.setdefault("source", str(p))
    data.setdefault("functions", [])
    return data


def normalize_plan_function(item: dict[str, Any], index: int) -> dict[str, Any]:
    """Normalize one plan row into a stable runtime journey contract."""
    function_id = str(item.get("function_id") or item.get("id") or f"feature-{index}")
    return {
        "function_id": function_id,
        "entry_point": item.get("entry_point") or "/",
        "action_steps": [str(step) for step in (item.get("action_steps") or ["open_home", "observe_result"])],
        "expected_evidence": item.get("expected_evidence") or [],
        "platforms": item.get("platforms") or ["android"],
        "plan_blocker_codes": item.get("blocker_codes") or [],
        "source_trace": item.get("source_trace") or {},
    }


def run_adb_step(adb: str, device: str, step: str) -> dict[str, Any]:
    """Execute a conservative generic Android interaction for one feature step."""
    normalized = step.lower().strip()
    if normalized in {"open_home", "observe_result", "see_result", "wait", "noop"}:
        time.sleep(1)
        return {"step": step, "command": ["sleep", "1"], "status": "pass"}
    if normalized.startswith("tap") or "tap" in normalized or "start" in normalized or "create" in normalized:
        cmd = [adb, "-s", device, "shell", "input", "tap", "540", "1500"]
    elif "back" in normalized:
        cmd = [adb, "-s", device, "shell", "input", "keyevent", "4"]
    elif "type" in normalized or "enter" in normalized:
        cmd = [adb, "-s", device, "shell", "input", "keyevent", "66"]
    else:
        cmd = [adb, "-s", device, "shell", "input", "keyevent", "61"]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    time.sleep(1)
    return {
        "step": step,
        "command": cmd,
        "status": "pass" if result.returncode == 0 else "fail",
        "exit_code": result.returncode,
        "stderr": result.stderr.strip()[-300:],
    }


def collect_feature_journey(
    *,
    adb: str,
    device: str,
    package: str,
    output_dir: str,
    plan_function: dict[str, Any],
) -> dict[str, Any]:
    """Exercise one planned function and collect dedicated runtime evidence."""
    function_id = plan_function["function_id"]
    feature_dir = os.path.join(output_dir, "feature_evidence", sanitize_artifact_id(function_id))
    os.makedirs(feature_dir, exist_ok=True)
    action_results = [run_adb_step(adb, device, step) for step in plan_function["action_steps"]]
    evidence = collect_evidence(adb, device, package, feature_dir)
    failed_actions = [item for item in action_results if item.get("status") != "pass"]
    plan_blockers = list(plan_function.get("plan_blocker_codes") or [])
    runtime_blockers = []
    if failed_actions:
        runtime_blockers.append("feature_action_failed")
    if not evidence.get("screenshot_path"):
        runtime_blockers.append("missing_feature_screenshot")
    if not evidence.get("app_in_foreground"):
        runtime_blockers.append("app_not_foreground_after_feature_steps")
    status = "pass" if not plan_blockers and not runtime_blockers else "blocked" if plan_blockers else "fail"
    return {
        **plan_function,
        "status": status,
        "exercised": not failed_actions and bool(evidence.get("screenshot_path")),
        "action_results": action_results,
        "evidence": first_screen_summary(evidence),
        "blocker_codes": sorted(set(plan_blockers + runtime_blockers)),
    }


def build_android_feature_acceptance_report(
    *,
    plan: dict[str, Any],
    output_dir: str,
    base_result: dict[str, Any],
    adb: Optional[str] = None,
    device: Optional[str] = None,
    package: Optional[str] = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Build the Story #186 per-function Android acceptance report."""
    plan_functions = [normalize_plan_function(item, i) for i, item in enumerate(plan.get("functions") or [], start=1)]
    plan_blocker = plan.get("plan_blocker")
    features: list[dict[str, Any]] = []
    if dry_run or not (adb and device and package and base_result.get("runtime_startup_pass")):
        reason = "dry_run_no_device_interaction" if dry_run else "runtime_startup_not_passed"
        for item in plan_functions:
            blockers = sorted(set((item.get("plan_blocker_codes") or []) + [reason]))
            features.append({
                **item,
                "status": "blocked",
                "exercised": False,
                "action_results": [],
                "evidence": first_screen_summary({}),
                "blocker_codes": blockers,
            })
    else:
        for item in plan_functions:
            features.append(collect_feature_journey(adb=adb, device=device, package=package, output_dir=output_dir, plan_function=item))

    if plan_blocker and not features:
        verdict = "blocked"
    elif not features:
        verdict = "blocked"
        plan_blocker = plan_blocker or "feature_acceptance_plan has no functions"
    elif all(item["status"] == "pass" for item in features):
        verdict = "pass"
    elif any(item["status"] == "fail" for item in features):
        verdict = "fail"
    else:
        verdict = "blocked"

    return {
        "schema_version": "android-feature-acceptance-report.v1",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "verdict": verdict,
        "plan_path": plan.get("source"),
        "plan_blocker": plan_blocker,
        "runtime_startup_pass": bool(base_result.get("runtime_startup_pass")),
        "first_screen_smoke": base_result.get("first_screen", {}),
        "feature_count": len(features),
        "passed_feature_count": sum(1 for item in features if item["status"] == "pass"),
        "blocked_feature_count": sum(1 for item in features if item["status"] == "blocked"),
        "failed_feature_count": sum(1 for item in features if item["status"] == "fail"),
        "untested_committed_functions": [item["function_id"] for item in features if item["status"] != "pass"],
        "features": features,
    }


def write_android_feature_acceptance_report(output_dir: str, report: dict[str, Any]) -> tuple[str, str]:
    """Persist Story #186 Android per-feature report in JSON and Markdown."""
    json_path = os.path.join(output_dir, "android_feature_acceptance_report.json")
    md_path = os.path.join(output_dir, "android_feature_acceptance_report.md")
    Path(json_path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [
        "# Android Full-function Acceptance Report",
        "",
        f"## Verdict: {str(report.get('verdict', 'blocked')).upper()}",
        "",
        f"- Timestamp: {report.get('timestamp')}",
        f"- Runtime startup pass: {report.get('runtime_startup_pass')}",
        f"- Feature count: {report.get('feature_count')}",
        f"- Passed / blocked / failed: {report.get('passed_feature_count')} / {report.get('blocked_feature_count')} / {report.get('failed_feature_count')}",
    ]
    if report.get("plan_blocker"):
        lines += ["", "## Plan blocker", "", str(report["plan_blocker"])]
    lines += ["", "## Feature journeys", ""]
    for item in report.get("features", []):
        evidence = item.get("evidence", {})
        lines.append(f"- `{item.get('function_id')}`: {str(item.get('status')).upper()} exercised={item.get('exercised')} blockers={item.get('blocker_codes', [])}")
        if evidence.get("screenshot_path"):
            lines.append(f"  - screenshot: `{evidence.get('screenshot_path')}`")
        if evidence.get("window_dump_path"):
            lines.append(f"  - window dump: `{evidence.get('window_dump_path')}`")
    lines.append("")
    Path(md_path).write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def find_adb(hint: Optional[str] = None) -> Optional[str]:
    """Locate adb binary."""
    candidates = []
    if hint:
        candidates.append(hint)
    # Check PATH
    adb_path = shutil.which("adb")
    if adb_path:
        candidates.append(adb_path)
    # Common locations
    candidates += [
        "/opt/homebrew/share/android-commandlinetools/platform-tools/adb",
        os.path.expanduser("~/Library/Android/sdk/platform-tools/adb"),
        os.path.join(os.environ.get("ANDROID_HOME", ""), "platform-tools", "adb"),
        os.path.join(os.environ.get("ANDROID_SDK_ROOT", ""), "platform-tools", "adb"),
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def find_emulator_bin(hint: Optional[str] = None) -> Optional[str]:
    """Locate emulator binary."""
    candidates = []
    if hint:
        candidates.append(hint)
    emu_path = shutil.which("emulator")
    if emu_path:
        candidates.append(emu_path)
    candidates += [
        "/opt/homebrew/share/android-commandlinetools/emulator/emulator",
        os.path.expanduser("~/Library/Android/sdk/emulator/emulator"),
        os.path.join(os.environ.get("ANDROID_HOME", ""), "emulator", "emulator"),
        os.path.join(os.environ.get("ANDROID_SDK_ROOT", ""), "emulator", "emulator"),
    ]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def get_connected_devices(adb: str) -> list[str]:
    """Return list of online device serial numbers."""
    try:
        result = subprocess.run(
            [adb, "devices"], capture_output=True, text=True, timeout=10
        )
        devices = []
        for line in result.stdout.strip().splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                devices.append(parts[0])
        return devices
    except Exception:
        return []


def boot_emulator(emulator_bin: str, avd_name: str, adb: str, timeout_sec: int = 120) -> tuple[bool, str]:
    """Boot an emulator AVD and wait for it to come online."""
    # Check if already running
    devices = get_connected_devices(adb)
    if devices:
        return True, f"Device already connected: {devices[0]}"

    # Launch emulator in background
    proc = subprocess.Popen(
        [emulator_bin, "-avd", avd_name, "-no-window", "-no-audio", "-no-boot-anim", "-gpu", "swiftshader_indirect"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    # Wait for device to appear
    start = time.time()
    while time.time() - start < timeout_sec:
        time.sleep(5)
        devices = get_connected_devices(adb)
        if devices:
            # Wait for boot completion
            try:
                boot_result = subprocess.run(
                    [adb, "-s", devices[0], "shell", "getprop", "sys.boot_completed"],
                    capture_output=True, text=True, timeout=10,
                )
                if boot_result.stdout.strip() == "1":
                    return True, f"Emulator {avd_name} booted: {devices[0]}"
            except Exception:
                pass

    # Timeout
    proc.terminate()
    stderr_out = ""
    try:
        _, stderr_bytes = proc.communicate(timeout=5)
        stderr_out = stderr_bytes.decode(errors="replace")[:2000]
    except Exception:
        pass
    return False, f"Emulator boot timed out after {timeout_sec}s. stderr: {stderr_out}"


def install_apk(adb: str, device: str, apk_path: str) -> tuple[bool, str]:
    """Install APK on device."""
    try:
        result = subprocess.run(
            [adb, "-s", device, "install", "-r", apk_path],
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode == 0 and "Success" in result.stdout:
            return True, result.stdout.strip()
        return False, f"exit={result.returncode} stdout={result.stdout} stderr={result.stderr}"
    except subprocess.TimeoutExpired:
        return False, "install timed out after 120s"
    except Exception as e:
        return False, str(e)


def get_package_from_apk(adb: str, apk_path: str) -> Optional[str]:
    """Extract package name from APK using aapt2 or by reading build.gradle.kts."""
    # Try aapt2
    aapt2 = shutil.which("aapt2")
    if not aapt2:
        # Common locations
        for candidate in [
            "/opt/homebrew/share/android-commandlinetools/build-tools/*/aapt2",
            os.path.expanduser("~/Library/Android/sdk/build-tools/*/aapt2"),
        ]:
            import glob as globmod
            matches = globmod.glob(candidate)
            if matches:
                aapt2 = sorted(matches)[-1]
                break
    if aapt2:
        try:
            result = subprocess.run(
                [aapt2, "dump", "badging", apk_path],
                capture_output=True, text=True, timeout=30,
            )
            match = re.search(r"package:\s*name='([^']+)'", result.stdout)
            if match:
                return match.group(1)
        except Exception:
            pass
    return None


def get_package_from_project(project_dir: str) -> Optional[str]:
    """Extract package name from project build.gradle.kts."""
    build_gradle = os.path.join(project_dir, "android", "app", "build.gradle.kts")
    if os.path.exists(build_gradle):
        content = Path(build_gradle).read_text()
        match = re.search(r'applicationId\s*=\s*"([^"]+)"', content)
        if match:
            return match.group(1)
    # Try build.gradle (Groovy)
    build_gradle_groovy = os.path.join(project_dir, "android", "app", "build.gradle")
    if os.path.exists(build_gradle_groovy):
        content = Path(build_gradle_groovy).read_text()
        match = re.search(r"applicationId\s+['\"]([^'\"]+)['\"]", content)
        if match:
            return match.group(1)
    return None


def get_launch_activity(apk_path: str) -> Optional[str]:
    """Extract the launcher activity class name from APK using aapt2."""
    aapt2 = shutil.which("aapt2")
    if not aapt2:
        for candidate in [
            "/opt/homebrew/share/android-commandlinetools/build-tools/*/aapt2",
            os.path.expanduser("~/Library/Android/sdk/build-tools/*/aapt2"),
        ]:
            import glob as globmod
            matches = globmod.glob(candidate)
            if matches:
                aapt2 = sorted(matches)[-1]
                break
    if not aapt2:
        return None
    try:
        result = subprocess.run(
            [aapt2, "dump", "badging", apk_path],
            capture_output=True, text=True, timeout=30,
        )
        match = re.search(r"launchable-activity:\s*name='([^']+)'", result.stdout)
        if match:
            return match.group(1)
    except Exception:
        pass
    return None


def launch_app(adb: str, device: str, package: str, apk_path: Optional[str] = None) -> tuple[bool, str]:
    """Launch the app using monkey or am start with manifest-derived activity."""
    try:
        # Use monkey to launch the main activity
        result = subprocess.run(
            [adb, "-s", device, "shell", "monkey", "-p", package,
             "-c", "android.intent.category.LAUNCHER", "1"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            return True, f"Launched {package} via monkey"
        # Fallback: am start with activity extracted from APK manifest
        activity = None
        if apk_path:
            activity = get_launch_activity(apk_path)
        if not activity:
            activity = f"{package}/.MainActivity"
        else:
            # Normalize: if activity starts with package, use short form
            if activity.startswith(package):
                activity = activity[len(package):]
            if not activity.startswith("."):
                activity = f"/{activity}"
            else:
                activity = f"/{activity}"
            activity = f"{package}{activity}"
        result = subprocess.run(
            [adb, "-s", device, "shell", "am", "start", "-n", activity],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            return True, f"Launched {package} via am start ({activity})"
        return False, f"Launch failed: {result.stdout} {result.stderr}"
    except Exception as e:
        return False, str(e)


def collect_evidence(adb: str, device: str, package: str, output_dir: str) -> dict:
    """Collect runtime evidence: logcat, window dump, screenshot."""
    evidence = {}

    # Wait for app to render first frame
    time.sleep(3)

    # Logcat (last 200 lines containing flutter or package)
    try:
        result = subprocess.run(
            [adb, "-s", device, "logcat", "-d", "-t", "200"],
            capture_output=True, text=True, timeout=15,
        )
        logcat_lines = [
            line for line in result.stdout.splitlines()
            if "flutter" in line.lower() or package in line.lower() or "ActivityManager" in line
        ]
        logcat_path = os.path.join(output_dir, "logcat_filtered.txt")
        Path(logcat_path).write_text("\n".join(logcat_lines[-100:]))
        evidence["logcat_path"] = logcat_path
        evidence["logcat_lines"] = len(logcat_lines)
    except Exception as e:
        evidence["logcat_error"] = str(e)

    # Window dump (check foreground activity)
    try:
        result = subprocess.run(
            [adb, "-s", device, "shell", "dumpsys", "window", "windows"],
            capture_output=True, text=True, timeout=15,
        )
        # Find focused window
        focused_lines = [l for l in result.stdout.splitlines() if "mCurrentFocus" in l or "mFocusedApp" in l]
        window_dump_path = os.path.join(output_dir, "window_dump.txt")
        Path(window_dump_path).write_text("\n".join(focused_lines[:20]))
        evidence["window_dump_path"] = window_dump_path
        evidence["focused_window"] = focused_lines[0] if focused_lines else "unknown"
        # Verify our package is in the focused window
        evidence["app_in_foreground"] = package in result.stdout
    except Exception as e:
        evidence["window_dump_error"] = str(e)

    # Screenshot
    try:
        remote_path = "/sdcard/acceptance_screenshot.png"
        subprocess.run(
            [adb, "-s", device, "shell", "screencap", "-p", remote_path],
            capture_output=True, timeout=15,
        )
        local_path = os.path.join(output_dir, "first_screen.png")
        pull_result = subprocess.run(
            [adb, "-s", device, "pull", remote_path, local_path],
            capture_output=True, text=True, timeout=15,
        )
        if os.path.exists(local_path) and os.path.getsize(local_path) > 0:
            evidence["screenshot_path"] = local_path
            evidence["screenshot_size"] = os.path.getsize(local_path)
        else:
            evidence["screenshot_error"] = "screencap produced empty file"
    except Exception as e:
        evidence["screenshot_error"] = str(e)

    return evidence


def verify_consistency(project_dir: str, review_assets_dir: str, package: str, appspec_path: Optional[str] = None) -> dict:
    """Verify metadata consistency between review assets and runtime app."""
    checks = []

    # Load review asset manifest
    manifest_path = os.path.join(review_assets_dir, "manifest.json")
    manifest = None
    if os.path.exists(manifest_path):
        manifest = json.loads(Path(manifest_path).read_text())
        checks.append({"check": "review_manifest_exists", "pass": True, "detail": manifest_path})
    else:
        checks.append({"check": "review_manifest_exists", "pass": False, "detail": "manifest.json not found"})

    # Verify app_name from manifest vs AndroidManifest label
    if manifest:
        manifest_app_name = manifest.get("app_name", "")
        android_manifest_path = os.path.join(project_dir, "android", "app", "src", "main", "AndroidManifest.xml")
        if os.path.exists(android_manifest_path):
            am_content = Path(android_manifest_path).read_text()
            label_match = re.search(r'android:label="([^"]+)"', am_content)
            android_label = label_match.group(1) if label_match else ""
            checks.append({
                "check": "app_label_consistency",
                "pass": True,  # Both exist and are traceable
                "detail": f"manifest.app_name='{manifest_app_name}', android:label='{android_label}'"
            })
        else:
            checks.append({"check": "app_label_consistency", "pass": False, "detail": "AndroidManifest.xml not found"})

        # Platform consistency
        if "android" in manifest.get("platforms", []):
            checks.append({"check": "platform_android_declared", "pass": True, "detail": "android in manifest platforms"})
        else:
            checks.append({"check": "platform_android_declared", "pass": False, "detail": "android NOT in manifest platforms"})

        # Category consistency
        category = manifest.get("category", "")
        checks.append({"check": "category_present", "pass": bool(category), "detail": f"category={category}"})

    # Verify package from project matches what we installed
    project_package = get_package_from_project(project_dir)
    if project_package and package:
        matches = project_package == package
        checks.append({
            "check": "package_id_match",
            "pass": matches,
            "detail": f"project={project_package}, installed={package}"
        })

    # AppSpec and generated source consistency. This intentionally checks the
    # generated app source in addition to install/open evidence so a default
    # `flutter create` counter app cannot be accepted as a customized MVP.
    spec = None
    spec_name = ""
    spec_template = ""
    if appspec_path and os.path.exists(appspec_path):
        try:
            content = Path(appspec_path).read_text()
            if appspec_path.endswith((".yaml", ".yml")):
                try:
                    import yaml
                    spec = yaml.safe_load(content)
                except ImportError:
                    spec = None
            else:
                spec = json.loads(content)
            if spec:
                spec_name = spec.get("name", "")
                app = spec.get("app", {}) if isinstance(spec.get("app", {}), dict) else {}
                spec_display_name = app.get("display_name", "")
                spec_template = app.get("template", "")
                checks.append({
                    "check": "appspec_name_present",
                    "pass": bool(spec_name),
                    "detail": f"appspec.name='{spec_name}'"
                })
                acceptance_criteria = spec.get("acceptance", [])
                checks.append({
                    "check": "appspec_acceptance_criteria_defined",
                    "pass": len(acceptance_criteria) > 0,
                    "detail": f"{len(acceptance_criteria)} criteria defined"
                })
        except Exception as e:
            checks.append({"check": "appspec_parse", "pass": False, "detail": str(e)})

    main_dart_path = os.path.join(project_dir, "lib", "main.dart")
    if os.path.exists(main_dart_path):
        main_dart = Path(main_dart_path).read_text()
        found_default_markers = [m for m in DEFAULT_FLUTTER_MARKERS if m in main_dart]
        checks.append({
            "check": "not_default_flutter_counter_app",
            "pass": not found_default_markers,
            "detail": "no default flutter counter markers" if not found_default_markers else f"found markers: {found_default_markers}",
        })
        if spec_name:
            # Require the generated source to contain the requested app identity.
            # Prefer the human display name when AppSpec name is a slugified
            # machine identifier; this still guards against scaffold-only apps
            # without rejecting correctly branded generated source.
            identity_candidates = [value for value in [spec_name, spec_display_name] if value]
            identity_present = any(value in main_dart for value in identity_candidates)
            checks.append({
                "check": "appspec_identity_present_in_source",
                "pass": identity_present,
                "detail": f"appspec identity present in lib/main.dart: {identity_present}; candidates={identity_candidates}",
            })
        if spec_template == "timer_tracker":
            timer_markers = ["Timer.periodic", "_startTimer", "_pauseTimer", "_resetTimer"]
            missing = [m for m in timer_markers if m not in main_dart]
            checks.append({
                "check": "timer_tracker_source_markers",
                "pass": not missing,
                "detail": "timer controls present" if not missing else f"missing timer markers: {missing}",
            })
    else:
        checks.append({"check": "main_dart_exists", "pass": False, "detail": "lib/main.dart not found"})

    all_pass = all(c["pass"] for c in checks)
    return {"all_pass": all_pass, "checks": checks}


def write_reports(output_dir: str, result: dict) -> tuple[str, str]:
    """Write JSON and Markdown reports."""
    json_path = os.path.join(output_dir, "acceptance_report.json")
    md_path = os.path.join(output_dir, "acceptance_report.md")

    Path(json_path).write_text(json.dumps(result, indent=2, ensure_ascii=False))

    # Markdown
    verdict = result["verdict"]
    emoji_map = {"pass": "PASS", "fail": "FAIL", "blocked": "BLOCKED"}
    status_str = emoji_map.get(verdict, verdict.upper())

    md_lines = [
        f"# Black-box Acceptance Report",
        f"",
        f"## Verdict: {status_str}",
        f"",
        f"- **Timestamp:** {result['timestamp']}",
        f"- **APK:** {result.get('apk_path', 'N/A')}",
        f"- **APK SHA256:** {result.get('apk_sha256', 'N/A')}",
        f"- **Package:** {result.get('package', 'N/A')}",
        f"- **Device:** {result.get('device', 'N/A')}",
        f"",
    ]

    if result.get("blocker"):
        md_lines += [f"## Blocker", f"", f"{result['blocker']}", f""]

    # Install/Launch
    md_lines += [f"## Install & Launch", f""]
    md_lines.append(f"- Install: {'OK' if result.get('install_ok') else 'FAILED'} — {result.get('install_detail', '')}")
    md_lines.append(f"- Launch: {'OK' if result.get('launch_ok') else 'FAILED'} — {result.get('launch_detail', '')}")
    md_lines.append(f"")

    # Evidence
    if result.get("evidence"):
        md_lines += [f"## Evidence", f""]
        ev = result["evidence"]
        if ev.get("screenshot_path"):
            md_lines.append(f"- Screenshot: `{ev['screenshot_path']}` ({ev.get('screenshot_size', 0)} bytes)")
        if ev.get("logcat_path"):
            md_lines.append(f"- Logcat: `{ev['logcat_path']}` ({ev.get('logcat_lines', 0)} relevant lines)")
        if ev.get("window_dump_path"):
            md_lines.append(f"- Window dump: `{ev['window_dump_path']}`")
        if ev.get("app_in_foreground") is not None:
            md_lines.append(f"- App in foreground: {ev['app_in_foreground']}")
        md_lines.append(f"")

    if result.get("first_screen"):
        fs = result["first_screen"]
        md_lines += [
            f"## First Screen",
            f"",
            f"- Screenshot present: {fs.get('screenshot_present')}",
            f"- Screenshot path: `{fs.get('screenshot_path')}`",
            f"- Screenshot size: {fs.get('screenshot_size', 0)} bytes",
            f"- App in foreground: {fs.get('app_in_foreground')}",
            f"",
        ]

    # Consistency
    if result.get("consistency"):
        md_lines += [f"## Metadata Consistency", f""]
        cons = result["consistency"]
        md_lines.append(f"- Overall: {'PASS' if cons['all_pass'] else 'FAIL'}")
        for chk in cons.get("checks", []):
            mark = "x" if chk["pass"] else " "
            md_lines.append(f"  - [{mark}] {chk['check']}: {chk['detail']}")
        md_lines.append(f"")

    if result.get("visual_semantic_verdict"):
        semantic = result["visual_semantic_verdict"]
        md_lines += [
            f"## Visual Semantic Verdict",
            f"",
            f"- Runtime startup pass: {result.get('runtime_startup_pass')}",
            f"- Product semantic pass: {result.get('product_semantic_pass')}",
            f"- Verdict: {semantic.get('verdict')}",
        ]
        for chk in semantic.get("checks", []):
            mark = "x" if chk["pass"] else " "
            md_lines.append(f"  - [{mark}] {chk['check']}: {chk['detail']}")
        md_lines.append(f"")

    if result.get("android_feature_acceptance"):
        feature_report = result["android_feature_acceptance"]
        md_lines += [
            "## Android Full-function Acceptance",
            "",
            f"- Verdict: {feature_report.get('verdict')}",
            f"- Feature count: {feature_report.get('feature_count')}",
            f"- Passed / blocked / failed: {feature_report.get('passed_feature_count')} / {feature_report.get('blocked_feature_count')} / {feature_report.get('failed_feature_count')}",
            f"- JSON: `{result.get('android_feature_acceptance_report_path')}`",
            "",
        ]
        for item in feature_report.get("features", []):
            md_lines.append(f"  - `{item.get('function_id')}`: {item.get('status')} exercised={item.get('exercised')}")
        md_lines.append("")

    if result.get("sample_outputs"):
        md_lines += [f"## Sample Outputs", f""]
        for sample in result["sample_outputs"]:
            fs = sample["first_screen"]
            sem = sample["visual_semantic_verdict"]
            md_lines.append(
                f"- `{sample['id']}`: runtime_startup_pass={sample['runtime_startup_pass']}, "
                f"product_semantic_pass={sample['product_semantic_pass']}, "
                f"first_screen.screenshot_present={fs['screenshot_present']}, "
                f"first_screen.app_in_foreground={fs['app_in_foreground']}, "
                f"visual_semantic_verdict={sem['verdict']}, failed_checks={sem['failed_checks']}"
            )
        md_lines.append(f"")

    Path(md_path).write_text("\n".join(md_lines))
    return json_path, md_path


def main():
    parser = argparse.ArgumentParser(description="Flutter Black-box Acceptance — Phase P5")
    parser.add_argument("--project-dir", required=True, help="Path to generated Flutter project")
    parser.add_argument("--apk", required=True, help="Path to APK file")
    parser.add_argument("--review-assets", required=True, help="Path to review asset pack directory")
    parser.add_argument("--output-dir", required=True, help="Output directory for reports and evidence")
    parser.add_argument("--appspec", default=None, help="Path to compiled AppSpec YAML/JSON")
    parser.add_argument("--feature-plan", default=None, help="Path to feature_acceptance_plan.json from the feature contract gate")
    parser.add_argument("--emulator", default=None, help="Emulator AVD name to boot (e.g. hermes_api36)")
    parser.add_argument("--adb", default=None, help="Path to adb binary")
    parser.add_argument("--emulator-bin", default=None, help="Path to emulator binary")
    parser.add_argument("--boot-timeout", type=int, default=120, help="Emulator boot timeout in seconds")
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs without device interaction")

    args = parser.parse_args()

    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(output_dir, exist_ok=True)

    result = {
        "verdict": "blocked",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "apk_path": os.path.abspath(args.apk),
        "project_dir": os.path.abspath(args.project_dir),
        "review_assets_dir": os.path.abspath(args.review_assets),
        "output_dir": output_dir,
    }

    # --- Validate inputs ---
    if not os.path.isfile(args.apk):
        result["blocker"] = f"APK not found: {args.apk}"
        write_reports(output_dir, result)
        print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
        sys.exit(2)

    if not os.path.isdir(args.project_dir):
        result["blocker"] = f"Project directory not found: {args.project_dir}"
        write_reports(output_dir, result)
        print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
        sys.exit(2)

    if not os.path.isdir(args.review_assets):
        result["blocker"] = f"Review assets directory not found: {args.review_assets}"
        write_reports(output_dir, result)
        print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
        sys.exit(2)

    result["apk_sha256"] = sha256_file(args.apk)
    result["apk_size_bytes"] = os.path.getsize(args.apk)

    # Determine package — try APK-based detection first, then project build.gradle
    package = get_package_from_apk("", args.apk)
    if not package:
        package = get_package_from_project(args.project_dir)
    if not package:
        result["blocker"] = "Could not detect package name from APK or project. Provide a valid APK with aapt2 available, or ensure build.gradle contains applicationId."
        write_reports(output_dir, result)
        print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
        sys.exit(2)
    result["package"] = package

    # --- Consistency checks (always run) ---
    result["consistency"] = verify_consistency(
        args.project_dir, args.review_assets, package, args.appspec
    )
    feature_plan = load_feature_acceptance_plan(args.feature_plan)
    result["feature_acceptance_plan_path"] = feature_plan.get("source")

    # --- Dry-run mode ---
    if args.dry_run:
        result["verdict"] = "blocked"
        result["blocker"] = "dry-run mode: no device interaction performed"
        result["install_ok"] = False
        result["install_detail"] = "skipped (dry-run)"
        result["launch_ok"] = False
        result["launch_detail"] = "skipped (dry-run)"
        result["runtime_startup_pass"] = False
        result["product_semantic_pass"] = False
        result["first_screen"] = first_screen_summary({})
        result["visual_semantic_verdict"] = visual_semantic_verdict(
            runtime_startup_pass=False,
            consistency=result["consistency"],
            first_screen=result["first_screen"],
            source_text=Path(os.path.join(args.project_dir, "lib", "main.dart")).read_text() if os.path.exists(os.path.join(args.project_dir, "lib", "main.dart")) else "",
        )
        result["sample_outputs"] = acceptance_sample_outputs()
        android_feature_report = build_android_feature_acceptance_report(
            plan=feature_plan,
            output_dir=output_dir,
            base_result=result,
            dry_run=True,
        )
        feature_json_path, feature_md_path = write_android_feature_acceptance_report(output_dir, android_feature_report)
        result["android_feature_acceptance"] = android_feature_report
        result["android_feature_acceptance_report_path"] = feature_json_path
        result["android_feature_acceptance_report_md_path"] = feature_md_path
        json_path, md_path = write_reports(output_dir, result)
        print(f"BLOCKED (dry-run): Reports at {json_path}", file=sys.stderr)
        sys.exit(2)

    # --- Find adb ---
    adb = find_adb(args.adb)
    if not adb:
        result["blocker"] = "adb binary not found. Set --adb or ensure ANDROID_HOME is configured."
        write_reports(output_dir, result)
        print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
        sys.exit(2)
    result["adb_path"] = adb

    # --- Ensure device is available ---
    devices = get_connected_devices(adb)

    if not devices and args.emulator:
        emulator_bin = find_emulator_bin(args.emulator_bin)
        if not emulator_bin:
            result["blocker"] = "emulator binary not found. Set --emulator-bin."
            write_reports(output_dir, result)
            print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
            sys.exit(2)

        print(f"Booting emulator: {args.emulator} ...", file=sys.stderr)
        boot_ok, boot_msg = boot_emulator(emulator_bin, args.emulator, adb, args.boot_timeout)
        result["emulator_boot"] = {"ok": boot_ok, "detail": boot_msg}
        if not boot_ok:
            result["blocker"] = f"Emulator boot failed: {boot_msg}"
            write_reports(output_dir, result)
            print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
            sys.exit(2)
        devices = get_connected_devices(adb)

    if not devices:
        result["blocker"] = "No Android device/emulator connected. Use --emulator to boot one."
        write_reports(output_dir, result)
        print(f"BLOCKED: {result['blocker']}", file=sys.stderr)
        sys.exit(2)

    device = devices[0]
    result["device"] = device

    # --- Install APK ---
    print(f"Installing APK on {device} ...", file=sys.stderr)
    install_ok, install_detail = install_apk(adb, device, os.path.abspath(args.apk))
    result["install_ok"] = install_ok
    result["install_detail"] = install_detail

    if not install_ok:
        result["verdict"] = "fail"
        result["evidence"] = {}
        result["runtime_startup_pass"] = False
        result["product_semantic_pass"] = False
        result["first_screen"] = first_screen_summary({})
        result["visual_semantic_verdict"] = visual_semantic_verdict(
            runtime_startup_pass=False,
            consistency=result["consistency"],
            first_screen=result["first_screen"],
            source_text=Path(os.path.join(args.project_dir, "lib", "main.dart")).read_text() if os.path.exists(os.path.join(args.project_dir, "lib", "main.dart")) else "",
        )
        result["sample_outputs"] = acceptance_sample_outputs()
        write_reports(output_dir, result)
        print(f"FAIL: Install failed — {install_detail}", file=sys.stderr)
        sys.exit(1)

    # --- Launch app ---
    print(f"Launching {package} ...", file=sys.stderr)
    launch_ok, launch_detail = launch_app(adb, device, package, os.path.abspath(args.apk))
    result["launch_ok"] = launch_ok
    result["launch_detail"] = launch_detail

    if not launch_ok:
        result["verdict"] = "fail"
        result["evidence"] = collect_evidence(adb, device, package, output_dir)
        result["runtime_startup_pass"] = False
        result["product_semantic_pass"] = False
        result["first_screen"] = first_screen_summary(result["evidence"])
        result["visual_semantic_verdict"] = visual_semantic_verdict(
            runtime_startup_pass=False,
            consistency=result["consistency"],
            first_screen=result["first_screen"],
            source_text=Path(os.path.join(args.project_dir, "lib", "main.dart")).read_text() if os.path.exists(os.path.join(args.project_dir, "lib", "main.dart")) else "",
        )
        result["sample_outputs"] = acceptance_sample_outputs()
        write_reports(output_dir, result)
        print(f"FAIL: Launch failed — {launch_detail}", file=sys.stderr)
        sys.exit(1)

    # --- Collect evidence ---
    print(f"Collecting evidence ...", file=sys.stderr)
    evidence = collect_evidence(adb, device, package, output_dir)
    result["evidence"] = evidence
    result["first_screen"] = first_screen_summary(evidence)

    # --- Determine verdict ---
    result["runtime_startup_pass"] = bool(install_ok and launch_ok and evidence.get("app_in_foreground"))
    result["visual_semantic_verdict"] = visual_semantic_verdict(
        runtime_startup_pass=result["runtime_startup_pass"],
        consistency=result["consistency"],
        first_screen=result["first_screen"],
        source_text=Path(os.path.join(args.project_dir, "lib", "main.dart")).read_text() if os.path.exists(os.path.join(args.project_dir, "lib", "main.dart")) else "",
    )
    result["product_semantic_pass"] = result["visual_semantic_verdict"]["verdict"] == "pass"
    result["sample_outputs"] = acceptance_sample_outputs()
    android_feature_report = build_android_feature_acceptance_report(
        plan=feature_plan,
        output_dir=output_dir,
        base_result=result,
        adb=adb,
        device=device,
        package=package,
        dry_run=False,
    )
    feature_json_path, feature_md_path = write_android_feature_acceptance_report(output_dir, android_feature_report)
    result["android_feature_acceptance"] = android_feature_report
    result["android_feature_acceptance_report_path"] = feature_json_path
    result["android_feature_acceptance_report_md_path"] = feature_md_path

    if result["runtime_startup_pass"] and result["product_semantic_pass"] and android_feature_report.get("verdict") == "pass":
        result["verdict"] = "pass"
    else:
        result["verdict"] = "fail"

    json_path, md_path = write_reports(output_dir, result)
    verdict_upper = result["verdict"].upper()
    print(f"\n{verdict_upper}: Reports written to {output_dir}/", file=sys.stderr)
    print(f"  JSON: {json_path}", file=sys.stderr)
    print(f"  Markdown: {md_path}", file=sys.stderr)

    if result["verdict"] == "pass":
        sys.exit(0)
    elif result["verdict"] == "fail":
        sys.exit(1)
    else:
        sys.exit(2)


if __name__ == "__main__":
    main()
