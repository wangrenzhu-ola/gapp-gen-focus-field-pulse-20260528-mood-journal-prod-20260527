#!/usr/bin/env python3
"""Validate Flutter review metadata against AppSpec and runtime evidence."""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPORT_NAME = "metadata_consistency_report.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_structured(path: Path):
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        return yaml.safe_load(text)
    return json.loads(text)


def artifact(path: Path, role: str) -> dict:
    path = path.resolve()
    ref = {"path": str(path), "role": role, "exists": path.exists()}
    if path.exists() and path.is_file():
        data = path.read_bytes()
        ref["size_bytes"] = len(data)
        ref["sha256"] = hashlib.sha256(data).hexdigest()
        ref["observed_at"] = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    return ref


def finding(fid: str, severity: str, verdict: str, message: str, sources: list, outputs: list, remediation: str) -> dict:
    return {
        "id": fid,
        "severity": severity,
        "verdict": verdict,
        "message": message,
        "source_artifacts": sources,
        "output_artifacts": outputs,
        "remediation": remediation,
    }


def normalize_words(value) -> set:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return {w for w in re.findall(r"[a-zA-Z][a-zA-Z0-9_+-]{2,}", text.lower())}


def app_terms(appspec: dict) -> set:
    terms = set()
    for key in ("app", "user_value", "pages", "flows", "data_model", "permissions", "store_metadata", "acceptance"):
        terms.update(normalize_words(appspec.get(key, "")))
    terms.update({"app", "user", "users", "screen", "screens", "feature", "features", "core", "main", "default"})
    return terms


SCREENSHOT_GENERIC_TERMS = {
    "active", "activity", "android", "app", "bar", "button", "caption", "card", "complete",
    "completed", "completion", "countdown", "default", "description", "device", "dialog",
    "display", "displayed", "example", "feature", "features", "flow", "frame", "home",
    "initial", "interaction", "its", "layout", "load", "main", "orientation", "page", "pages",
    "phone", "portrait", "ready", "result", "running", "screen", "screens", "screenshot", "shown",
    "showing", "state", "successful", "success", "system", "title", "use", "visible",
}

HIGH_RISK_UNSUPPORTED_CLAIM_TERMS = {
    "ai", "automated", "brokerage", "crypto", "dashboard", "farming", "market", "predictions",
    "stock", "stocks", "trades", "trading", "wallet", "wallets", "yield",
}


def screenshot_claim_words(shot: dict) -> set:
    """Return user-visible claim words from screenshot copy, excluding structural fields."""
    claim_fields = ("description", "captures_feature", "caption", "title", "subtitle", "headline", "copy")
    words = set()
    for field in claim_fields:
        value = shot.get(field)
        if value:
            words.update(normalize_words(value))
    return words


def first_existing(*paths: Path) -> Path:
    for path in paths:
        if path.exists():
            return path
    return paths[0]


def load_screenshot_plan(path: Path):
    if path.is_dir():
        shots = []
        for idx, item in enumerate(sorted(path.glob("*.md")), start=1):
            shots.append({
                "id": item.stem,
                "screen": "home" if idx == 1 else "home",
                "description": item.read_text(encoding="utf-8"),
                "captures_feature": "",
            })
        return shots
    return load_structured(path)


def collect_assets(review_dir: Path) -> dict:
    files = {
        "store_descriptions": first_existing(review_dir / "store_descriptions.json", review_dir / "store_listing.md"),
        "privacy_notes": first_existing(review_dir / "privacy_notes.txt", review_dir / "permissions_privacy.md"),
        "permissions_explanation": first_existing(review_dir / "permissions_explanation.txt", review_dir / "permissions_privacy.md"),
        "screenshot_plan": first_existing(review_dir / "screenshot_plan.json", review_dir / "screenshots"),
        "preflight_report": first_existing(review_dir / "preflight_report.json", review_dir / "preflight_report.md"),
        "generation_log": first_existing(review_dir / "generation_log.json", review_dir / "manifest.json"),
    }
    loaded = {}
    errors = {}
    for name, path in files.items():
        if not path.exists():
            errors[name] = f"Missing required review asset: {path}"
            continue
        try:
            if name == "screenshot_plan":
                loaded[name] = load_screenshot_plan(path)
            else:
                loaded[name] = load_structured(path) if path.suffix == ".json" else path.read_text(encoding="utf-8")
        except Exception as exc:
            errors[name] = f"Unreadable review asset {path}: {exc}"
    return {"files": files, "loaded": loaded, "errors": errors}


def runtime_readbacks(acceptance_dir: Path, acceptance_result: dict) -> list:
    candidates = []
    for key in ("screenshot_path", "runtime_summary_path", "ui_readback_path"):
        value = acceptance_result.get(key)
        if value:
            candidates.append(Path(value))
    evidence = acceptance_result.get("evidence") if isinstance(acceptance_result.get("evidence"), dict) else {}
    first_screen = acceptance_result.get("first_screen") if isinstance(acceptance_result.get("first_screen"), dict) else {}
    for source in (evidence, first_screen):
        for key in ("screenshot_path", "window_dump_path", "logcat_path", "runtime_summary_path", "ui_readback_path"):
            value = source.get(key)
            if value:
                candidates.append(Path(value))
    for name in ("screenshot.png", "first_screen.png", "runtime_summary.json", "ui_readback.json", "window_dump.txt"):
        candidates.append(acceptance_dir / name)
    seen = set()
    existing = []
    for path in candidates:
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        seen.add(resolved)
        if path.exists() and path.is_file():
            existing.append(path)
    return existing


def check_required_inputs(appspec_path: Path, review: dict, acceptance_result_path: Path, acceptance_result, readbacks: list) -> list:
    findings = []
    sources = [artifact(appspec_path, "appspec")]
    for name, message in review["errors"].items():
        path = review["files"][name]
        findings.append(finding(
            f"missing_or_unreadable_{name}", "error", "BLOCK", message, sources, [artifact(path, name)],
            f"Regenerate or repair {path} before running metadata consistency.",
        ))

    acceptance_artifact = artifact(acceptance_result_path, "blackbox_acceptance_result")
    if not acceptance_result_path.exists():
        findings.append(finding(
            "missing_acceptance_result", "error", "BLOCK", f"Missing black-box acceptance result: {acceptance_result_path}",
            sources, [acceptance_artifact], f"Run flutter-blackbox-acceptance and write {acceptance_result_path}.",
        ))
    elif acceptance_result is None:
        findings.append(finding(
            "unreadable_acceptance_result", "error", "BLOCK", f"Unreadable black-box acceptance result: {acceptance_result_path}",
            sources, [acceptance_artifact], f"Repair {acceptance_result_path} so it is valid JSON.",
        ))
    elif str(acceptance_result.get("verdict", "")).upper() != "PASS":
        findings.append(finding(
            "acceptance_not_passed", "error", "BLOCK",
            f"Black-box acceptance verdict is {acceptance_result.get('verdict', 'UNKNOWN')}, not PASS.",
            sources + [acceptance_artifact], [acceptance_artifact],
            f"Fix runtime acceptance blockers in {acceptance_result_path} before approving metadata.",
        ))
    else:
        findings.append(finding(
            "acceptance_passed", "info", "PASS", "Black-box acceptance result is PASS.",
            sources + [acceptance_artifact], [acceptance_artifact], "No remediation required.",
        ))

    if not readbacks:
        findings.append(finding(
            "missing_runtime_readback", "error", "BLOCK", "No screenshot or runtime UI readback artifact is available.",
            sources + [acceptance_artifact], [], f"Capture screenshot.png or runtime_summary.json in {acceptance_result_path.parent}.",
        ))
    else:
        findings.append(finding(
            "runtime_readback_linked", "info", "PASS", "Runtime screenshot/readback artifact is present and linked.",
            sources + [acceptance_artifact], [artifact(p, "runtime_readback") for p in readbacks], "No remediation required.",
        ))
    return findings


def check_staleness(appspec_path: Path, review_files: dict, acceptance_path: Path, readbacks: list) -> list:
    if not acceptance_path.exists():
        return []
    checked_paths = [appspec_path] + [p for p in review_files.values() if p.exists()]
    newest_input_mtime = max(p.stat().st_mtime for p in checked_paths)
    runtime_paths = [acceptance_path] + readbacks
    stale = [p for p in runtime_paths if p.exists() and p.stat().st_mtime < newest_input_mtime]
    sources = [artifact(p, "metadata_input") for p in checked_paths]
    outputs = [artifact(p, "runtime_evidence") for p in runtime_paths]
    if stale:
        return [finding(
            "runtime_evidence_stale", "error", "BLOCK", "Runtime evidence is older than the AppSpec or review-assets inputs.",
            sources, outputs, f"Re-run black-box acceptance after updating {max(checked_paths, key=lambda p: p.stat().st_mtime)}.",
        )]
    return [finding(
        "runtime_evidence_fresh", "info", "PASS", "Runtime evidence is not older than checked metadata inputs.",
        sources, outputs, "No remediation required.",
    )]


def check_metadata_claims(appspec: dict, appspec_path: Path, review: dict) -> list:
    findings = []
    terms = app_terms(appspec)
    store_path = review["files"]["store_descriptions"]
    screenshot_path = review["files"]["screenshot_plan"]
    privacy_path = review["files"]["privacy_notes"]
    permissions_path = review["files"]["permissions_explanation"]

    store = review["loaded"].get("store_descriptions")
    if store is not None:
        allowed = {"google", "play", "store", "platform", "label", "category", "description", "privacy", "url", "required", "compliance", "note", "reference", "references", "only", "all", "descriptions", "cross", "android", "appstore", "features"}
        unsupported = sorted((normalize_words(store) - terms - allowed) & HIGH_RISK_UNSUPPORTED_CLAIM_TERMS)
        if unsupported:
            findings.append(finding(
                "store_claims_not_tied_to_appspec", "error", "BLOCK",
                f"Store metadata includes high-risk claims not tied to AppSpec: {unsupported}",
                [artifact(appspec_path, "appspec")], [artifact(store_path, "store_descriptions")],
                f"Revise {store_path} so claims are derived from AppSpec pages, flows, acceptance, or store_metadata.",
            ))
        else:
            findings.append(finding(
                "store_claims_tied_to_appspec", "info", "PASS", "Store metadata claims are tied to AppSpec terms.",
                [artifact(appspec_path, "appspec")], [artifact(store_path, "store_descriptions")], "No remediation required.",
            ))

    screenshots = review["loaded"].get("screenshot_plan")
    if screenshots is not None:
        page_ids = {p.get("id") for p in appspec.get("pages", [])}
        page_ids.add("home")
        invalid = [shot.get("screen") for shot in screenshots if isinstance(shot, dict) and shot.get("screen") and shot.get("screen") not in page_ids]
        unsupported_by_shot = []
        allowed_screenshot_terms = terms | SCREENSHOT_GENERIC_TERMS
        for shot in screenshots:
            if not isinstance(shot, dict):
                continue
            unsupported = sorted((screenshot_claim_words(shot) - allowed_screenshot_terms) & HIGH_RISK_UNSUPPORTED_CLAIM_TERMS)
            if unsupported:
                unsupported_by_shot.append({
                    "id": shot.get("id"),
                    "screen": shot.get("screen"),
                    "unsupported_terms": unsupported[:12],
                })
        if invalid:
            findings.append(finding(
                "screenshot_plan_claims_unknown_screens", "error", "BLOCK",
                f"Screenshot plan references screens absent from AppSpec: {sorted(set(invalid))}",
                [artifact(appspec_path, "appspec")], [artifact(screenshot_path, "screenshot_plan")],
                f"Revise {screenshot_path} to reference AppSpec pages or documented runtime screens only.",
            ))
        if unsupported_by_shot:
            findings.append(finding(
                "screenshot_plan_claims_unsupported_features", "error", "BLOCK",
                f"Screenshot plan includes feature claims not tied to AppSpec: {unsupported_by_shot}",
                [artifact(appspec_path, "appspec")], [artifact(screenshot_path, "screenshot_plan")],
                f"Revise {screenshot_path} so screenshot descriptions and captured features are derived from AppSpec pages, flows, acceptance, or store metadata.",
            ))
        if not invalid and not unsupported_by_shot:
            findings.append(finding(
                "screenshot_plan_matches_appspec", "info", "PASS", "Screenshot plan references AppSpec-compatible screens and claims.",
                [artifact(appspec_path, "appspec")], [artifact(screenshot_path, "screenshot_plan")], "No remediation required.",
            ))

    permissions = set(appspec.get("permissions", []) or [])
    privacy_text = str(review["loaded"].get("privacy_notes", ""))
    permission_text = str(review["loaded"].get("permissions_explanation", ""))
    copy_text = (privacy_text + "\n" + permission_text).lower()
    missing_mentions = [p for p in permissions if p not in privacy_text + permission_text]
    claims_no_permissions = any(claim in copy_text for claim in (
        "does not request any special system permissions",
        "does not request special permissions",
        "none - this app does not request special permissions",
    ))
    if missing_mentions or (permissions and claims_no_permissions):
        findings.append(finding(
            "permissions_copy_not_tied_to_runtime_needs", "error", "BLOCK",
            "Permission/privacy copy is not consistent with declared AppSpec permissions.",
            [artifact(appspec_path, "appspec")], [artifact(privacy_path, "privacy_notes"), artifact(permissions_path, "permissions_explanation")],
            f"Revise {privacy_path} and {permissions_path} to name declared permissions and their runtime need.",
        ))
    else:
        findings.append(finding(
            "permissions_copy_consistent", "info", "PASS", "Permission/privacy copy is consistent with declared AppSpec permissions.",
            [artifact(appspec_path, "appspec")], [artifact(privacy_path, "privacy_notes"), artifact(permissions_path, "permissions_explanation")], "No remediation required.",
        ))
    return findings


def ensure_runtime_linked(findings: list) -> list:
    runtime_linked = any(a.get("role") == "runtime_readback" for f in findings for a in f.get("output_artifacts", []))
    if runtime_linked:
        return []
    return [finding(
        "runtime_evidence_not_linked_from_findings", "error", "BLOCK",
        "Runtime evidence exists only as ambient context or is missing; no finding links it.",
        [], [], "Add screenshot/readback artifact links to metadata consistency findings.",
    )]


def run_check(appspec_path: Path, review_dir: Path, acceptance_dir: Path, output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    appspec = load_structured(appspec_path)
    review = collect_assets(review_dir)
    acceptance_path = acceptance_dir / "acceptance_result.json"
    if not acceptance_path.exists():
        acceptance_path = acceptance_dir / "acceptance_report.json"
    acceptance_result = None
    if acceptance_path.exists():
        try:
            acceptance_result = json.loads(acceptance_path.read_text(encoding="utf-8"))
        except Exception:
            acceptance_result = None
    readbacks = runtime_readbacks(acceptance_dir, acceptance_result or {})

    findings = []
    findings.extend(check_required_inputs(appspec_path, review, acceptance_path, acceptance_result, readbacks))
    if not review["errors"]:
        findings.extend(check_metadata_claims(appspec, appspec_path, review))
    findings.extend(check_staleness(appspec_path, review["files"], acceptance_path, readbacks))
    findings.extend(ensure_runtime_linked(findings))

    report = {
        "schema_version": 1,
        "generated_at": now_iso(),
        "overall_verdict": "BLOCK" if any(f["verdict"] == "BLOCK" for f in findings) else "PASS",
        "inputs": {
            "appspec": artifact(appspec_path, "appspec"),
            "review_assets_dir": artifact(review_dir, "review_assets_dir"),
            "acceptance_dir": artifact(acceptance_dir, "acceptance_dir"),
        },
        "runtime_evidence": {
            "acceptance_result": artifact(acceptance_path, "blackbox_acceptance_result"),
            "readback_artifacts": [artifact(p, "runtime_readback") for p in readbacks],
        },
        "findings": findings,
    }
    (output_dir / REPORT_NAME).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description="Validate Flutter metadata consistency")
    parser.add_argument("--appspec", required=True, help="Compiled AppSpec YAML/JSON")
    parser.add_argument("--review-assets-dir", required=True, help="Directory written by flutter-review-assets")
    parser.add_argument("--acceptance-dir", required=True, help="Directory written by flutter-blackbox-acceptance")
    parser.add_argument("--output-dir", required=True, help="Directory for metadata_consistency_report.json")
    parser.add_argument("--json", action="store_true", help="Print report JSON to stdout")
    args = parser.parse_args()
    try:
        report = run_check(Path(args.appspec).resolve(), Path(args.review_assets_dir).resolve(), Path(args.acceptance_dir).resolve(), Path(args.output_dir).resolve())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"[{report['overall_verdict']}] {Path(args.output_dir) / REPORT_NAME}")
    sys.exit(0 if report["overall_verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
