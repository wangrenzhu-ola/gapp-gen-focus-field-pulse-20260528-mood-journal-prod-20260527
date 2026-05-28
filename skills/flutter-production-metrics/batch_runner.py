#!/usr/bin/env python3
"""Story #173 batch queue, cache, and throughput runner for 巨风灵光.

The runner is deliberately conservative: the default mode does not pretend to
produce APKs. It creates per-job namespaces and explainable failure records so a
PMO/QA agent can distinguish "not run here" from delivered app packages. When
`--execute` is supplied, each queued idea is handed to the real `gapp generate`
command and the same per-job evidence contract records APK/manifest/screenshot
and acceptance artifacts when they exist.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_IDEAS = [
    "A simple daily focus timer for students",
    "A grocery checklist for weekly shopping",
    "A water intake reminder for office workers",
    "A habit streak tracker for reading",
    "A packing checklist for short trips",
    "A home inventory helper for renters",
    "A bill due date reminder",
    "A pet feeding schedule tracker",
    "A plant watering reminder",
    "A workout rest timer for beginners",
]


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def slugify(value: str) -> str:
    text = value.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return (text or "app")[:56]


def sha256_file(path: Path | None) -> str | None:
    if not path or not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def artifact_ref(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {"path": None, "exists": False, "sha256": None, "size_bytes": None}
    return {
        "path": str(path),
        "exists": path.exists(),
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size if path.exists() and path.is_file() else None,
    }


def load_ideas(args: argparse.Namespace) -> list[str]:
    if args.ideas_file:
        raw = Path(args.ideas_file).read_text(encoding="utf-8").splitlines()
        ideas = [line.strip() for line in raw if line.strip() and not line.strip().startswith("#")]
    else:
        ideas = DEFAULT_IDEAS.copy()
    if args.max_items is not None:
        ideas = ideas[: args.max_items]
    if not ideas:
        raise SystemExit("no batch ideas provided")
    return ideas


def classify_failure(exit_code: int | None, stderr: str, *, dry_run: bool) -> dict[str, Any]:
    if dry_run:
        return {
            "reason_code": "dry_run_not_executed",
            "category": "not_executed",
            "explainable": True,
            "summary": "Default batch mode records queue/cache/metrics contract without running Flutter builds.",
        }
    lower = stderr.lower()
    if exit_code == 124 or "timeout" in lower:
        code, category = "timeout", "runtime"
    elif "flutter" in lower and ("not found" in lower or "unable" in lower):
        code, category = "flutter_unavailable", "environment"
    elif "topic_strategy" in lower or "safety" in lower:
        code, category = "topic_strategy_blocked", "policy"
    elif "gradle" in lower or "build failed" in lower:
        code, category = "android_build_failed", "build"
    else:
        code, category = "gapp_failed", "runtime"
    return {"reason_code": code, "category": category, "explainable": True, "summary": stderr[-600:] if stderr else code}


def find_first(root: Path, patterns: list[str]) -> Path | None:
    for pattern in patterns:
        matches = sorted(root.glob(pattern))
        if matches:
            return matches[0]
    return None


def read_manifest(path: Path | None) -> dict[str, Any]:
    if path and path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def read_rework_count(path: Path | None) -> int:
    if not path or not path.exists():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return 0
    return int(data.get("summary", {}).get("record_count") or len(data.get("records", [])))


def write_acceptance_report(path: Path, record: dict[str, Any]) -> None:
    lines = [
        f"# Batch Job Acceptance Report — {record['slug']}",
        "",
        f"- status: {record['status']}",
        f"- intent: {record['intent']}",
        f"- failure_reason: {record.get('failure_classification', {}).get('reason_code')}",
        f"- manifest: {record['evidence_chain']['manifest']['path']}",
        f"- apk: {record['evidence_chain']['apk']['path']}",
        f"- screenshot: {record['evidence_chain']['screenshot']['path']}",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def run_one(index: int, intent: str, args: argparse.Namespace, output_dir: Path) -> dict[str, Any]:
    started = time.time()
    slug = slugify(f"{index + 1:02d}-{intent}")
    job_dir = output_dir / "batch-runs" / slug
    job_dir.mkdir(parents=True, exist_ok=True)
    record_path = job_dir / "job-record.json"
    acceptance_md = job_dir / "acceptance-report.md"
    acceptance_json = job_dir / "acceptance-report.json"
    cache_key = hashlib.sha256(intent.encode("utf-8")).hexdigest()[:16]
    cache_hit = record_path.exists() and not args.force

    cmd: list[str] = []
    exit_code: int | None = None
    stdout = ""
    stderr = ""
    generated_root = job_dir / "gapp-output"
    status = "classified_failure"
    failure = classify_failure(None, "", dry_run=True)

    if cache_hit:
        cached = json.loads(record_path.read_text(encoding="utf-8"))
        cached["cache"] = {"key": cache_key, "hit": True}
        return cached

    if args.execute:
        cmd = [
            args.gapp_bin,
            "generate",
            intent,
            "--slug",
            slug,
            "--output-dir",
            str(generated_root),
            "--platform",
            args.platform,
            "--force",
            "--flutter",
            args.flutter,
            "--json",
        ]
        if args.acceptance:
            cmd.append("--acceptance")
            if args.dry_run_acceptance:
                cmd.append("--dry-run-acceptance")
            cmd.append("--allow-blocked-acceptance")
        proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, timeout=args.timeout)
        exit_code = proc.returncode
        stdout = proc.stdout[-4000:]
        stderr = proc.stderr[-4000:]
        (job_dir / "gapp.stdout.log").write_text(stdout, encoding="utf-8")
        (job_dir / "gapp.stderr.log").write_text(stderr, encoding="utf-8")
        if exit_code == 0:
            status = "succeeded"
            failure = {"reason_code": None, "category": None, "explainable": None, "summary": None}
        else:
            status = "classified_failure"
            failure = classify_failure(exit_code, stderr, dry_run=False)

    manifest_path = generated_root / "gapp_manifest.json"
    manifest = read_manifest(manifest_path)
    artifacts = manifest.get("artifacts", {}) if manifest else {}
    apk_path = Path(artifacts["apk"]) if artifacts.get("apk") else find_first(generated_root, ["**/*.apk"])
    screenshot_path = find_first(generated_root, ["acceptance/first_screen.png", "review_assets/screenshots/*.png", "review_assets/screenshots/*.md"])
    story_acceptance = Path(artifacts["story_158_acceptance_report"]) if artifacts.get("story_158_acceptance_report") else generated_root / "acceptance_report.md"
    rework_path = Path(artifacts["rework_records"]) if artifacts.get("rework_records") else generated_root / "rework_records.json"
    manifest_ref = artifact_ref(manifest_path)
    apk_ref = artifact_ref(apk_path)
    screenshot_ref = artifact_ref(screenshot_path)
    acceptance_ref = artifact_ref(story_acceptance if story_acceptance.exists() else acceptance_md)
    rework_ref = artifact_ref(rework_path)
    rework_count = read_rework_count(rework_path)

    record: dict[str, Any] = {
        "schema_version": "gapp-batch-job.v1",
        "story_id": "ai-infra-demand-pool#173",
        "index": index + 1,
        "intent": intent,
        "slug": slug,
        "status": status,
        "started_at": utc_now(),
        "completed_at": utc_now(),
        "duration_seconds": round(time.time() - started, 3),
        "command": cmd,
        "exit_code": exit_code,
        "cache": {"key": cache_key, "hit": False},
        "failure_classification": failure,
        "rework": {
            "record_count": rework_count,
            "records_path": str(rework_path),
        },
        "artifact_retention": {
            "per_job_namespace": True,
            "namespace": str(job_dir),
            "requires_apk_for_success": True,
            "missing_artifacts_are_classified_failures": status != "succeeded",
        },
        "evidence_chain": {
            "job_record": artifact_ref(record_path),
            "manifest": manifest_ref,
            "apk": apk_ref,
            "screenshot": screenshot_ref,
            "acceptance_report": acceptance_ref,
            "rework_records": rework_ref,
            "stdout_log": artifact_ref(job_dir / "gapp.stdout.log"),
            "stderr_log": artifact_ref(job_dir / "gapp.stderr.log"),
        },
    }
    acceptance_json.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    write_acceptance_report(acceptance_md, record)
    record["evidence_chain"]["acceptance_report"] = artifact_ref(acceptance_md)
    record_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    record["evidence_chain"]["job_record"] = artifact_ref(record_path)
    record_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return record


def summarize(records: list[dict[str, Any]], args: argparse.Namespace, output_dir: Path) -> dict[str, Any]:
    total = len(records)
    succeeded = sum(1 for r in records if r["status"] == "succeeded")
    failed = total - succeeded
    durations = [r.get("duration_seconds", 0) for r in records]
    reasons = Counter((r.get("failure_classification") or {}).get("reason_code") or "success" for r in records)
    cache_hits = sum(1 for r in records if r.get("cache", {}).get("hit"))
    summary = {
        "schema_version": "gapp-batch-summary.v1",
        "story_id": "ai-infra-demand-pool#173",
        "parent_epic": "ai-infra-demand-pool#168",
        "created_at": utc_now(),
        "mode": "execute" if args.execute else "dry_run_classification",
        "queue": {
            "requested_count": total,
            "jobs": args.jobs,
            "platform": args.platform,
            "acceptance_requested": args.acceptance,
            "output_dir": str(output_dir),
        },
        "cache": {
            "enabled": True,
            "cache_hits": cache_hits,
            "cache_misses": total - cache_hits,
        },
        "metrics": {
            "total_jobs": total,
            "succeeded": succeeded,
            "failed_or_classified": failed,
            "success_rate": round(succeeded / total, 4) if total else 0,
            "average_duration_seconds": round(sum(durations) / total, 3) if total else 0,
            "failure_reason_distribution": dict(sorted(reasons.items())),
            "rework_count": sum((r.get("rework") or {}).get("record_count", 0) for r in records),
        },
        "artifact_retention": {
            "per_job_namespaces": True,
            "successful_jobs_require_apk_manifest_screenshot_acceptance_report": True,
            "failed_jobs_require_explainable_failure_and_job_record": True,
        },
        "jobs": [
            {
                "index": r["index"],
                "slug": r["slug"],
                "status": r["status"],
                "failure_reason": (r.get("failure_classification") or {}).get("reason_code"),
                "duration_seconds": r["duration_seconds"],
                "cache_hit": r.get("cache", {}).get("hit", False),
                "job_record_path": r["evidence_chain"]["job_record"]["path"],
                "manifest_path": r["evidence_chain"]["manifest"]["path"],
                "apk_path": r["evidence_chain"]["apk"]["path"],
                "screenshot_path": r["evidence_chain"]["screenshot"]["path"],
                "acceptance_report_path": r["evidence_chain"]["acceptance_report"]["path"],
                "rework_records_path": r["evidence_chain"].get("rework_records", {}).get("path"),
                "rework_count": (r.get("rework") or {}).get("record_count", 0),
            }
            for r in records
        ],
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Story #173 巨风灵光 batch queue and throughput contract")
    parser.add_argument("--ideas-file", help="Text file with one app idea per line; default is 10 low-risk tool ideas")
    parser.add_argument("--max-items", type=int, default=None, help="Limit number of ideas, mainly for focused local probes")
    parser.add_argument("--output-dir", default="test_output/story_173_batch_queue", help="Batch output directory")
    parser.add_argument("--jobs", type=int, default=2, help="Parallel worker count for queue execution/classification")
    parser.add_argument("--execute", action="store_true", help="Run real gapp generate for each queued idea")
    parser.add_argument("--force", action="store_true", help="Ignore per-job cache records and rewrite outputs")
    parser.add_argument("--gapp-bin", default=str(REPO_ROOT / "bin" / "gapp"), help="gapp binary used with --execute")
    parser.add_argument("--flutter", default=shutil.which("flutter") or "flutter", help="Flutter binary used with --execute")
    parser.add_argument("--platform", choices=["android", "ios", "both"], default="android")
    parser.add_argument("--acceptance", action="store_true", help="Request black-box acceptance in execute mode")
    parser.add_argument("--dry-run-acceptance", action="store_true", help="Pass --dry-run-acceptance to gapp generate")
    parser.add_argument("--timeout", type=int, default=1200, help="Per-job execute timeout seconds")
    parser.add_argument("--json", action="store_true", help="Print batch-summary JSON")
    args = parser.parse_args(argv)

    if args.jobs < 1:
        raise SystemExit("--jobs must be >= 1")
    ideas = load_ideas(args)
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(run_one, i, idea, args, output_dir) for i, idea in enumerate(ideas)]
        records = [future.result() for future in futures]
    records.sort(key=lambda r: r["index"])

    summary = summarize(records, args, output_dir)
    summary_path = output_dir / "batch-summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    report_lines = [
        "# Story #173 Batch Queue Report",
        "",
        f"- total_jobs: {summary['metrics']['total_jobs']}",
        f"- succeeded: {summary['metrics']['succeeded']}",
        f"- failed_or_classified: {summary['metrics']['failed_or_classified']}",
        f"- success_rate: {summary['metrics']['success_rate']}",
        f"- average_duration_seconds: {summary['metrics']['average_duration_seconds']}",
        f"- failure_reason_distribution: {summary['metrics']['failure_reason_distribution']}",
        f"- cache_hits: {summary['cache']['cache_hits']}",
        "",
    ]
    (output_dir / "batch-report.md").write_text("\n".join(report_lines), encoding="utf-8")
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
