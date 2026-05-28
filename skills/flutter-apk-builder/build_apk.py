#!/usr/bin/env python3
"""Flutter Platform Builder - Phase P4.

Builds generated Flutter projects into Android APKs or unsigned iOS simulator
app bundles, captures sanitized logs, and writes machine-readable metadata.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from shared.hash_utils import sha256_file


def _run(cmd: list[str], *, cwd: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def get_flutter_version(flutter_bin: str) -> dict:
    for cmd in ([flutter_bin, "--version", "--machine"], [flutter_bin, "--version"]):
        try:
            result = _run(cmd, timeout=30)
            if result.returncode == 0:
                if cmd[-1] == "--machine":
                    return json.loads(result.stdout)
                return {"raw": result.stdout.strip()}
        except Exception:
            pass
    return {"error": "could not determine flutter version"}


def tool_version(cmd: list[str]) -> dict:
    try:
        result = _run(cmd, timeout=30)
        return {"exit_code": result.returncode, "stdout": result.stdout.strip()[-2000:], "stderr": result.stderr.strip()[-1000:]}
    except Exception as exc:
        return {"error": str(exc)}


def ensure_android_scaffold(project_dir: str, flutter_bin: str) -> Tuple[bool, str]:
    android_dir = os.path.join(project_dir, "android")
    if os.path.exists(os.path.join(android_dir, "build.gradle")) or os.path.exists(os.path.join(android_dir, "build.gradle.kts")):
        return True, "android scaffold already present"
    if os.path.exists(android_dir):
        shutil.rmtree(android_dir)
    result = _run([flutter_bin, "create", "--platforms=android", "--overwrite", "."], cwd=project_dir, timeout=120)
    if result.returncode != 0:
        return False, f"flutter create --platforms=android failed:\n{result.stdout}\n{result.stderr}"
    return True, "android scaffold regenerated via flutter create"


def ensure_ios_scaffold(project_dir: str, flutter_bin: str) -> Tuple[bool, str]:
    ios_dir = os.path.join(project_dir, "ios")
    if os.path.isdir(os.path.join(ios_dir, "Runner.xcodeproj")):
        return True, "ios scaffold already present"
    if os.path.exists(ios_dir):
        shutil.rmtree(ios_dir)
    result = _run([flutter_bin, "create", "--platforms=ios", "--overwrite", "."], cwd=project_dir, timeout=120)
    if result.returncode != 0:
        return False, f"flutter create --platforms=ios failed:\n{result.stdout}\n{result.stderr}"
    return True, "ios scaffold regenerated via flutter create"


def sanitize_log(text: str) -> str:
    blocked = ["password", "keystore", "key.properties", "signingconfig", "provisioningprofile", "developmentteam"]
    return "\n".join(line for line in text.splitlines() if not any(marker in line.lower().replace(" ", "") for marker in blocked))


def sha256_dir(path: str) -> str:
    import hashlib

    root = Path(path)
    h = hashlib.sha256()
    for file_path in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(file_path.relative_to(root).as_posix().encode() + b"\0")
        with file_path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
    return h.hexdigest()


def dir_size(path: str) -> int:
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def diagnose_size_anomaly(artifact_path: str, build_mode: str, *, artifact_type: str = "android_apk") -> dict:
    size_bytes = dir_size(artifact_path) if os.path.isdir(artifact_path) else os.path.getsize(artifact_path)
    size_mb = size_bytes / (1024 * 1024)
    thresholds = {
        "android_apk": {"debug": (80, 150), "profile": (50, 100), "release": (30, 80)},
        "ios_simulator_app_bundle": {"debug": (180, 350), "profile": (120, 250), "release": (120, 250)},
    }
    warn, critical = thresholds.get(artifact_type, thresholds["android_apk"]).get(build_mode, (80, 150))
    status = "critical" if size_mb > critical else ("warning" if size_mb > warn else "ok")
    diagnostics: list[str] = []
    if status != "ok":
        diagnostics.append("Verify build mode is expected; debug/simulator artifacts include extra debug support files.")
        diagnostics.append("Check platform/ABI filtering and ensure unrelated build artifacts are not bundled.")
        diagnostics.append("Check for large assets/fonts/data files and enable release shrinking where applicable.")
    return {"size_bytes": size_bytes, "size_mb": round(size_mb, 2), "build_mode": build_mode, "status": status, "diagnostics": diagnostics}


def ios_blocker_taxonomy(stdout: str, stderr: str) -> dict:
    text = f"{stdout}\n{stderr}".lower()
    if "cocoapods" in text or "pod install" in text:
        return {"blocker_code": "ios_cocoapods_blocked", "blocker_reason": "CocoaPods dependency resolution/install failed for the unsigned iOS simulator lane."}
    if "xcode" in text or "xcodebuild" in text:
        return {"blocker_code": "ios_xcodebuild_blocked", "blocker_reason": "Xcode/xcodebuild failed during unsigned iOS simulator build."}
    if "signing" in text or "provision" in text or "development team" in text:
        return {"blocker_code": "ios_signing_configuration_blocked", "blocker_reason": "Device/App Store signing configuration is unavailable; simulator/unsigned lane remains the supported evidence path."}
    if "simulator" in text:
        return {"blocker_code": "ios_simulator_build_blocked", "blocker_reason": "iOS simulator build failed before producing Runner.app."}
    return {"blocker_code": "ios_build_failed", "blocker_reason": "Flutter iOS simulator build failed; see sanitized build.log."}


def locate_android_apk(project_dir: str, build_mode: str) -> str | None:
    candidates = [
        os.path.join(project_dir, "build", "app", "outputs", "flutter-apk", f"app-{build_mode}.apk"),
        os.path.join(project_dir, "build", "app", "outputs", "apk", build_mode, f"app-{build_mode}.apk"),
    ]
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    for root, _dirs, files in os.walk(os.path.join(project_dir, "build")):
        for name in files:
            if name.endswith(".apk"):
                return os.path.join(root, name)
    return None


def locate_ios_app(project_dir: str) -> str | None:
    preferred = os.path.join(project_dir, "build", "ios", "iphonesimulator", "Runner.app")
    if os.path.isdir(preferred):
        return preferred
    build_dir = Path(project_dir, "build")
    if build_dir.exists():
        for candidate in build_dir.rglob("*.app"):
            if candidate.is_dir():
                return str(candidate)
    return None


def build_platform(
    project_dir: str,
    flutter_bin: str,
    build_mode: str,
    output_dir: str,
    print_json: bool,
    *,
    platform: str = "android",
    target_platform: str = "android-arm64",
    ios_simulator_target: str | None = None,
) -> int:
    project_dir = os.path.abspath(project_dir)
    output_dir = os.path.abspath(output_dir)
    os.makedirs(output_dir, exist_ok=True)
    log_path = os.path.join(output_dir, "build.log")
    metadata_path = os.path.join(output_dir, "build_metadata.json")
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    metadata = {
        "project_dir": project_dir,
        "platform": platform,
        "build_mode": build_mode,
        "target_platform": target_platform if platform == "android" else None,
        "ios_simulator_target": ios_simulator_target,
        "signing_lane": "unsigned_simulator" if platform == "ios" else "default_android",
        "status": "pending",
        "started_at": started_at,
        "flutter_version": get_flutter_version(flutter_bin),
    }
    if platform == "ios":
        metadata["xcodebuild_version"] = tool_version(["xcodebuild", "-version"])
        metadata["simctl_available_devices"] = tool_version(["xcrun", "simctl", "list", "devices", "available"])

    scaffold_ok, scaffold_msg = ensure_ios_scaffold(project_dir, flutter_bin) if platform == "ios" else ensure_android_scaffold(project_dir, flutter_bin)
    metadata[f"{platform}_scaffold"] = scaffold_msg
    if not scaffold_ok:
        metadata["status"] = "blocked"
        metadata["blocker"] = scaffold_msg
        if platform == "ios":
            metadata.update(ios_blocker_taxonomy("", scaffold_msg))
        Path(metadata_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"BLOCKED: {scaffold_msg}", file=sys.stderr)
        return 1

    pub_result = _run([flutter_bin, "pub", "get"], cwd=project_dir, timeout=120)
    if pub_result.returncode != 0:
        metadata["status"] = "blocked"
        metadata["blocker"] = "flutter pub get failed"
        metadata["pub_get_exit_code"] = pub_result.returncode
        if platform == "ios":
            metadata.update(ios_blocker_taxonomy(pub_result.stdout, pub_result.stderr))
        Path(log_path).write_text(sanitize_log(pub_result.stdout + "\n" + pub_result.stderr), encoding="utf-8")
        Path(metadata_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        print("BLOCKED: flutter pub get failed", file=sys.stderr)
        return 1

    if platform == "ios":
        build_cmd = [flutter_bin, "build", "ios", "--simulator", f"--{build_mode}"]
    else:
        build_cmd = [flutter_bin, "build", "apk", f"--{build_mode}"]
        if target_platform:
            build_cmd += ["--target-platform", target_platform]
    print(f"Running: {' '.join(build_cmd)}")
    print(f"Project: {project_dir}")
    start = time.time()
    build_result = _run(build_cmd, cwd=project_dir, timeout=900)
    metadata["build_duration_seconds"] = round(time.time() - start, 1)
    metadata["build_exit_code"] = build_result.returncode
    metadata["build_command"] = build_cmd
    Path(log_path).write_text(sanitize_log(build_result.stdout + "\n" + build_result.stderr), encoding="utf-8")
    if build_result.returncode != 0:
        metadata["status"] = "failed"
        metadata["error_summary"] = sanitize_log(build_result.stderr or build_result.stdout)[-2000:] or "unknown error"
        if platform == "ios":
            metadata.update(ios_blocker_taxonomy(build_result.stdout, build_result.stderr))
        Path(metadata_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"BUILD FAILED (exit {build_result.returncode})", file=sys.stderr)
        if print_json:
            print(json.dumps(metadata, indent=2, ensure_ascii=False))
        return 1

    if platform == "ios":
        built_artifact = locate_ios_app(project_dir)
        if not built_artifact:
            metadata["status"] = "failed"
            metadata.update(ios_blocker_taxonomy(build_result.stdout, build_result.stderr))
            metadata["error_summary"] = "Build succeeded but Runner.app was not found"
            Path(metadata_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
            print("BUILD FAILED: Runner.app not found", file=sys.stderr)
            return 1
        artifact_type = "ios_simulator_app_bundle"
        artifact_path = os.path.join(output_dir, os.path.basename(built_artifact))
        if os.path.exists(artifact_path):
            shutil.rmtree(artifact_path)
        shutil.copytree(built_artifact, artifact_path)
        artifact_sha256 = sha256_dir(artifact_path)
        metadata["app_bundle_path"] = artifact_path
        metadata["app_bundle_original_path"] = built_artifact
        metadata["ios_lane"] = {"simulator_build": True, "unsigned": True, "device_signing": "not_required_for_simulator", "app_store_submission": "out_of_scope"}
    else:
        built_artifact = locate_android_apk(project_dir, build_mode)
        if not built_artifact:
            metadata["status"] = "failed"
            metadata["error_summary"] = "Build succeeded but APK file not found in build output"
            Path(metadata_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
            print("BUILD FAILED: APK not found", file=sys.stderr)
            return 1
        artifact_type = "android_apk"
        artifact_path = os.path.join(output_dir, os.path.basename(built_artifact))
        shutil.copy2(built_artifact, artifact_path)
        artifact_sha256 = sha256_file(artifact_path)
        metadata["apk_path"] = artifact_path
        metadata["apk_original_path"] = built_artifact

    size_report = diagnose_size_anomaly(artifact_path, build_mode, artifact_type=artifact_type)
    metadata.update({
        "status": "success",
        "artifact_type": artifact_type,
        "artifact_path": artifact_path,
        "sha256": artifact_sha256,
        "size_bytes": size_report["size_bytes"],
        "size_mb": size_report["size_mb"],
        "size_anomaly_report": size_report,
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })
    Path(metadata_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\nBUILD SUCCESS")
    print(f"  Artifact: {artifact_path}")
    print(f"  Size: {metadata['size_mb']} MB ({metadata['size_bytes']} bytes)")
    print(f"  SHA256: {artifact_sha256}")
    print(f"  Platform: {platform}")
    print(f"  Mode: {build_mode}")
    if platform == "android":
        print(f"  Target platform: {target_platform}")
    if size_report["status"] != "ok":
        print(f"\n  SIZE ANOMALY ({size_report['status'].upper()}):")
        for diagnostic in size_report["diagnostics"]:
            print(f"    - {diagnostic}")
    if print_json:
        print(json.dumps(metadata, indent=2, ensure_ascii=False))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Flutter Platform Builder - Phase P4")
    parser.add_argument("project_dir", help="Path to Flutter project directory")
    parser.add_argument("--flutter", default="flutter", help="Path to flutter binary")
    parser.add_argument("--build-mode", default="release", choices=["debug", "profile", "release"])
    parser.add_argument("--platform", default="android", choices=["android", "ios"], help="Build platform")
    parser.add_argument("--target-platform", default="android-arm64", help="Android target platform")
    parser.add_argument("--ios-simulator-target", default=None, help="iOS simulator target recorded in metadata")
    parser.add_argument("--output-dir", default=None, help="Output directory for artifact and metadata")
    parser.add_argument("--json", action="store_true", help="Print metadata JSON to stdout")
    args = parser.parse_args()
    if args.output_dir is None:
        args.output_dir = os.path.join(args.project_dir, "build_output")
    raise SystemExit(build_platform(
        args.project_dir,
        args.flutter,
        args.build_mode,
        args.output_dir,
        args.json,
        platform=args.platform,
        target_platform=args.target_platform,
        ios_simulator_target=args.ios_simulator_target,
    ))


if __name__ == "__main__":
    main()
