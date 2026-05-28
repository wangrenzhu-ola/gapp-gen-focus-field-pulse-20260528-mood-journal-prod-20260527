#!/usr/bin/env python3
"""Story #157 production metrics baseline runner.

Produces a schema-backed production manifest for one natural-language A-package
idea. The manifest is intentionally platform-aware (Android + iOS) even when a
platform cannot be built yet: missing Xcode/CocoaPods/signing data is recorded as
structured blocker data instead of being hidden or converted into success.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_HISTORICAL = REPO_ROOT / "docs" / "stories" / "157" / "historical_132_baseline.json"
SCHEMA_PATH = Path(__file__).with_name("production_manifest.schema.json")


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def run_probe(cmd: list[str], *, timeout: int = 20) -> dict[str, Any]:
    try:
        started = time.time()
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return {
            "cmd": cmd,
            "exit_code": result.returncode,
            "duration_seconds": round(time.time() - started, 3),
            "stdout": result.stdout.strip()[:4000],
            "stderr": result.stderr.strip()[:4000],
        }
    except FileNotFoundError:
        return {"cmd": cmd, "exit_code": 127, "duration_seconds": 0, "stdout": "", "stderr": f"{cmd[0]} not found"}
    except subprocess.TimeoutExpired as exc:
        return {
            "cmd": cmd,
            "exit_code": 124,
            "duration_seconds": timeout,
            "stdout": (exc.stdout or "")[:4000] if isinstance(exc.stdout, str) else "",
            "stderr": (exc.stderr or "")[:4000] if isinstance(exc.stderr, str) else "timeout",
        }


def detect_ios_readiness() -> dict[str, Any]:
    blockers: list[str] = []
    xcode_probe = run_probe(["xcodebuild", "-version"])
    pod_probe = run_probe(["pod", "--version"])
    sim_probe = run_probe(["xcrun", "simctl", "list", "devices", "available"], timeout=30)

    if platform.system() != "Darwin":
        blockers.append("ios_requires_macos")
    if xcode_probe["exit_code"] != 0:
        blockers.append("xcodebuild_unavailable")
    if pod_probe["exit_code"] != 0:
        blockers.append("cocoapods_unavailable")
    if sim_probe["exit_code"] != 0:
        blockers.append("ios_simulator_probe_failed")

    return {
        "host_os": platform.platform(),
        "xcode_version": xcode_probe["stdout"].splitlines()[0] if xcode_probe["exit_code"] == 0 and xcode_probe["stdout"] else None,
        "cocoapods_status": "available" if pod_probe["exit_code"] == 0 else "unavailable",
        "simulator_or_device": "ios-simulator-available" if sim_probe["exit_code"] == 0 and "iPhone" in sim_probe["stdout"] else None,
        "probes": {"xcodebuild": xcode_probe, "cocoapods": pod_probe, "simctl": sim_probe},
        "blockers": blockers,
    }


def platform_lane(platform_name: str, *, dry_run: bool, ios_readiness: dict[str, Any]) -> dict[str, Any]:
    if platform_name == "android":
        return {
            "platform": "android",
            "status": "skipped" if dry_run else "blocked",
            "artifact_type": "apk",
            "build_mode": "debug",
            "artifact_path": None,
            "artifact_size_bytes": None,
            "simulator_or_device": "android-emulator",
            "signing_status": "not_required",
            "xcode_version": None,
            "cocoapods_status": None,
            "build_log": None,
            "screenshot": None,
            "blockers": ["dry_run_no_android_build"] if dry_run else ["baseline_execute_not_implemented_in_this_mode"],
        }
    if platform_name == "ios":
        blockers = list(ios_readiness.get("blockers", []))
        # Story #157 establishes the metrics contract and readiness probe. The
        # real simulator build/install/launch lane is split into Story #164, so
        # record that gap explicitly instead of making an Android baseline look
        # like complete iOS production support.
        blockers.append("ios_simulator_build_deferred_to_story_164")
        if dry_run:
            blockers.append("dry_run_no_ios_build")
        return {
            "platform": "ios",
            "status": "skipped" if dry_run else ("blocked" if blockers else "skipped"),
            "artifact_type": "app",
            "build_mode": "debug-simulator",
            "artifact_path": None,
            "artifact_size_bytes": None,
            "simulator_or_device": ios_readiness.get("simulator_or_device"),
            "signing_status": "unsigned",
            "xcode_version": ios_readiness.get("xcode_version"),
            "cocoapods_status": ios_readiness.get("cocoapods_status"),
            "build_log": None,
            "screenshot": None,
            "blockers": blockers,
            "readiness_probe": ios_readiness,
        }
    raise ValueError(platform_name)


def run_gapp_baseline(intent: str, output_dir: Path, gapp_bin: str, flutter: str) -> dict[str, Any]:
    """Run the existing Android pipeline when explicitly requested.

    Story #157 keeps this opt-in so CI/smoke can validate the metrics contract
    without requiring Flutter/Xcode on every machine.
    """
    baseline_out = output_dir / "gapp_android_baseline"
    cmd = [gapp_bin, "generate", intent, "--slug", "story-157-baseline", "--output-dir", str(baseline_out), "--force", "--flutter", flutter, "--json"]
    started = time.time()
    result = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=900)
    return {
        "cmd": cmd,
        "exit_code": result.returncode,
        "duration_seconds": round(time.time() - started, 3),
        "stdout_path": str(output_dir / "gapp_android_baseline.stdout.log"),
        "stderr_path": str(output_dir / "gapp_android_baseline.stderr.log"),
        "output_dir": str(baseline_out),
        "manifest_path": str(baseline_out / "gapp_manifest.json"),
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
    }


def load_historical(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def build_manifest(args: argparse.Namespace) -> dict[str, Any]:
    started = time.time()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    ios_readiness = detect_ios_readiness()

    steps: dict[str, Any] = {}
    phase_durations: dict[str, float] = {}
    artifact_sizes: dict[str, int] = {}
    platform_blockers: dict[str, list[str]] = {}
    failure_taxonomy: list[str] = []

    execute_result = None
    if args.execute:
        step_started = time.time()
        execute_result = run_gapp_baseline(args.intent, output_dir, args.gapp_bin, args.flutter)
        Path(execute_result["stdout_path"]).write_text(execute_result.pop("stdout"), encoding="utf-8")
        Path(execute_result["stderr_path"]).write_text(execute_result.pop("stderr"), encoding="utf-8")
        steps["android_gapp_baseline"] = {
            "status": "pass" if execute_result["exit_code"] == 0 else "blocked",
            "duration_seconds": execute_result["duration_seconds"],
            "artifact_path": execute_result["manifest_path"] if execute_result["exit_code"] == 0 else None,
            "blocker": None if execute_result["exit_code"] == 0 else "gapp_android_baseline_failed",
            **execute_result,
        }
        phase_durations["android_gapp_baseline"] = round(time.time() - step_started, 3)
    else:
        steps["android_gapp_baseline"] = {
            "status": "skipped",
            "duration_seconds": 0,
            "artifact_path": None,
            "blocker": "dry_run_contract_validation_only",
        }

    steps["ios_readiness_probe"] = {
        "status": "blocked" if ios_readiness["blockers"] else "pass",
        "duration_seconds": sum(p.get("duration_seconds", 0) for p in ios_readiness["probes"].values()),
        "artifact_path": None,
        "blocker": ",".join(ios_readiness["blockers"]) or None,
    }
    phase_durations["ios_readiness_probe"] = steps["ios_readiness_probe"]["duration_seconds"]

    platforms = {
        "android": platform_lane("android", dry_run=not args.execute, ios_readiness=ios_readiness),
        "ios": platform_lane("ios", dry_run=not args.execute, ios_readiness=ios_readiness),
    }

    if execute_result and execute_result["exit_code"] == 0:
        gapp_manifest = Path(execute_result["manifest_path"])
        if gapp_manifest.exists():
            data = json.loads(gapp_manifest.read_text(encoding="utf-8"))
            apk = data.get("artifacts", {}).get("apk")
            build_meta = data.get("artifacts", {}).get("build_metadata")
            size = None
            if apk and Path(apk).exists():
                size = Path(apk).stat().st_size
                artifact_sizes["android_apk"] = size
            platforms["android"].update(
                {
                    "status": "pass",
                    "artifact_path": apk,
                    "artifact_size_bytes": size,
                    "build_log": str(Path(build_meta).with_name("build.log")) if build_meta else None,
                    "blockers": [],
                }
            )
    for name, lane in platforms.items():
        platform_blockers[name] = list(lane.get("blockers") or [])
        failure_taxonomy.extend(f"{name}:{b}" for b in platform_blockers[name])

    platform_has_blockers = any(platform_blockers.values())
    android_passed = args.execute and platforms["android"]["status"] == "pass"
    if android_passed and platform_has_blockers:
        status = "partial"
    elif android_passed:
        status = "pass"
    elif platform_has_blockers:
        status = "blocked"
    else:
        status = "partial"
    manifest = {
        "schema_version": "production-manifest.v1",
        "story_id": "ai-infra-demand-pool#157",
        "parent_epic": "ai-infra-demand-pool#155",
        "intent": args.intent,
        "status": status,
        "dry_run": not args.execute,
        "started_at": utc_now(),
        "completed_at": utc_now(),
        "schema_path": str(SCHEMA_PATH),
        "platforms": platforms,
        "steps": steps,
        "metrics": {
            "cycle_time_seconds": round(time.time() - started, 3),
            "phase_durations_seconds": phase_durations,
            "failure_reason_taxonomy": failure_taxonomy,
            "platform_blockers": platform_blockers,
            "artifact_sizes_bytes": artifact_sizes,
            "cache_hit_rate": None,
        },
        "historical_baseline": load_historical(Path(args.historical_132)),
    }
    return manifest


def validate_manifest_shape(manifest: dict[str, Any]) -> None:
    """Dependency-free invariant check mirroring the committed schema essentials."""
    required = ["schema_version", "story_id", "intent", "status", "platforms", "steps", "metrics", "historical_baseline"]
    missing = [key for key in required if key not in manifest]
    if missing:
        raise SystemExit(f"manifest missing keys: {missing}")
    for platform_name in ["android", "ios"]:
        lane = manifest["platforms"].get(platform_name)
        if not lane:
            raise SystemExit(f"missing platform lane: {platform_name}")
        for key in ["platform", "status", "artifact_type", "simulator_or_device", "signing_status", "build_log", "screenshot", "blockers"]:
            if key not in lane:
                raise SystemExit(f"platform {platform_name} missing {key}")
    ios = manifest["platforms"]["ios"]
    for key in ["xcode_version", "cocoapods_status", "readiness_probe"]:
        if key not in ios:
            raise SystemExit(f"iOS lane missing {key}")
    mappings = manifest["historical_baseline"].get("mappings", [])
    if not any(m.get("platform") == "android" for m in mappings):
        raise SystemExit("historical #132 mapping missing platform=android row")
    if not any(m.get("platform") == "ios" and m.get("evidence_class") == "gap_row" for m in mappings):
        raise SystemExit("historical #132 mapping missing iOS gap row")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Story #157 production baseline and emit production_manifest.json")
    parser.add_argument("intent", help="Natural-language app idea")
    parser.add_argument("--output-dir", default="test_output/story_157_production_baseline", help="Output directory")
    parser.add_argument("--execute", action="store_true", help="Actually run current gapp Android baseline; default is schema/probe dry-run")
    parser.add_argument("--gapp-bin", default=str(REPO_ROOT / "bin" / "gapp"), help="gapp binary used with --execute")
    parser.add_argument("--flutter", default=shutil.which("flutter") or "flutter", help="Flutter binary used with --execute")
    parser.add_argument("--historical-132", default=str(DEFAULT_HISTORICAL), help="Historical #132 mapping JSON")
    parser.add_argument("--manifest", default=None, help="Manifest output path; default <output-dir>/production_manifest.json")
    parser.add_argument("--json", action="store_true", help="Print manifest JSON")
    args = parser.parse_args(argv)

    manifest = build_manifest(args)
    validate_manifest_shape(manifest)
    manifest_path = Path(args.manifest).expanduser().resolve() if args.manifest else Path(args.output_dir).expanduser().resolve() / "production_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.json:
        print(json.dumps(manifest, indent=2, ensure_ascii=False))
    else:
        print(manifest_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
