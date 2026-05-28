#!/usr/bin/env python3
"""Read-only full-chain package alignment audit for gapp/autoByA outputs.

Issue #91 scope: four simulator screenshots are not enough for A-package parity.
This audit normalizes a package/artifact directory into the four lightweight
contracts gapp should learn from autoByA without bulk-porting autoByA:
PackageProfile, PackagePipeline, EvidencePack, and LearningLoop.

It is deliberately read-only. It scans a directory, writes JSON/Markdown reports,
and fails closed on thin source, missing product docs, missing evidence bindings,
stale cross-domain assets, and contradictory pass claims.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import struct
import time
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PATH = REPO_ROOT / "skills" / "package-profile-runtime" / "package_profile_runtime.py"
CORE_ROLES = ("dashboard", "agenda", "packing", "expenses")
DOMAIN_TERMS = ("worktrip", "trip", "agenda", "packing", "expense", "travel")
STALE_TERMS = ("pomodoro", "tomato", "timer", "android", "google play", "focus session", "番茄钟", "计时器")
TEXT_SUFFIXES = {".dart", ".md", ".yaml", ".yml", ".json", ".plist", ".swift", ".txt"}
IGNORE_PARTS = {".git", ".dart_tool", "build", ".gradle", "Pods", "DerivedData", "__pycache__"}
DOC_CONTRACTS = {
    "prd_or_appspec": ("prd", "appspec", "product_requirements", "requirements"),
    "feature_matrix": ("feature_matrix", "feature-matrix", "feature_taxonomy", "page_matrix", "role_coverage"),
    "implementation_blueprint": ("blueprint", "architecture", "implementation", "codebase_blueprint"),
    "test_matrix": ("test_matrix", "test-matrix", "regression_matrix", "acceptance_matrix"),
    "delivery_checklist": ("delivery_checklist", "delivery-checklist", "checklist", "prd_checklist"),
    "compliance_material_tracker": ("compliance", "material", "review_assets", "tracker", "store_listing", "permissions_privacy"),
}
SOURCE_DEPTH_TERMS = ("model", "service", "provider", "repository", "controller", "state", "store", "hive", "dao")


def load_runtime():
    spec = importlib.util.spec_from_file_location("package_profile_runtime", RUNTIME_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load runtime from {RUNTIME_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def png_dimensions(path: Path) -> list[int] | None:
    try:
        with path.open("rb") as f:
            header = f.read(24)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            return None
        width, height = struct.unpack(">II", header[16:24])
        return [int(width), int(height)]
    except OSError:
        return None


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_text(path: Path, limit: int = 200_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")[:limit]
    except OSError:
        return ""


def iter_files(artifact_dir: Path) -> list[Path]:
    files: list[Path] = []
    for path in artifact_dir.rglob("*"):
        if not path.is_file():
            continue
        if set(path.relative_to(artifact_dir).parts) & IGNORE_PARTS:
            continue
        files.append(path)
    return files


def collect_text(files: list[Path]) -> str:
    chunks: list[str] = []
    for path in files:
        if path.suffix.lower() in TEXT_SUFFIXES and path.stat().st_size < 800_000:
            chunks.append(read_text(path, 80_000))
    return "\n".join(chunks)


def first_existing(base: Path, names: list[str]) -> Path | None:
    for name in names:
        candidate = base / name
        if candidate.exists():
            return candidate
    return None


def infer_role(path: Path, index: int) -> str:
    lower = str(path).lower()
    for role in CORE_ROLES:
        if role.rstrip("s") in lower or role in lower:
            return role
    return CORE_ROLES[index] if index < len(CORE_ROLES) else f"screen_{index + 1}"


def discover_screenshots(artifact_dir: Path) -> list[dict[str, Any]]:
    candidates: list[Path] = []
    preferred_dirs = [
        artifact_dir / "ios_screenshots",
        artifact_dir / "screenshots",
        artifact_dir / "review_assets" / "screenshots",
        artifact_dir / "review_assets" / "store_screenshots",
        artifact_dir / ".claude" / "delivery",
    ]
    for directory in preferred_dirs:
        if directory.exists():
            candidates.extend(sorted(directory.glob("*.png")))
    if not candidates:
        candidates = sorted(artifact_dir.glob("*.png"))
    unique: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(path)
    shots = []
    for index, path in enumerate(unique):
        shots.append(
            {
                "role": infer_role(path, index),
                "path": str(path),
                "sha256": sha256(path),
                "sha16": sha256(path)[:16],
                "bytes": path.stat().st_size,
                "dimensions": png_dimensions(path),
                "source": "artifact_dir_scan",
            }
        )
    return shots


def discover_review_assets(artifact_dir: Path) -> dict[str, Any]:
    review_dir = artifact_dir / "review_assets"
    manifest = read_json(review_dir / "manifest.json") if review_dir.exists() else {}
    return {
        "store_listing": read_text(review_dir / "store_listing.md") if review_dir.exists() else "",
        "icon_spec": read_text(review_dir / "icon_spec.md") if review_dir.exists() else "",
        "permissions_privacy": read_text(review_dir / "permissions_privacy.md") if review_dir.exists() else "",
        "manifest": manifest,
        "metadata_summary": read_text(artifact_dir / "metadata_summary.md"),
        "product_report": read_text(artifact_dir / "product_report.md"),
    }


def infer_profile(artifact_dir: Path, text_blob: str) -> dict[str, Any]:
    manifest = read_json(first_existing(artifact_dir, ["gapp_manifest.json", "delivery_manifest.json", "package_run_manifest.json", "appspec.yaml"]) or Path("/missing"))
    name = (
        manifest.get("display_name")
        or manifest.get("app_name")
        or manifest.get("name")
        or manifest.get("package_profile", {}).get("display_name")
        or "WorkTrip Companion"
    )
    bundle = (
        manifest.get("bundle_id")
        or manifest.get("bundleId")
        or manifest.get("package_profile", {}).get("bundle_id")
        or "com.jufeng.preview.worktripCompanion"
    )
    lower = text_blob.lower() + " " + str(name).lower()
    terms = sorted({term for term in DOMAIN_TERMS if term in lower})
    return {
        "name": name,
        "display_name": name,
        "bundleId": bundle,
        "category": "travel",
        "domain_terms": terms or list(DOMAIN_TERMS),
    }


def role_coverage(text_blob: str, screenshots: list[dict[str, Any]]) -> dict[str, dict[str, bool]]:
    lower = text_blob.lower()
    shot_roles = {str(shot.get("role", "")).lower() for shot in screenshots}
    coverage: dict[str, dict[str, bool]] = {}
    for role in CORE_ROLES:
        needle = role.rstrip("s")
        coverage[role] = {
            "text": needle in lower or role in lower,
            "screenshot": role in shot_roles or needle in shot_roles,
        }
    return coverage


def load_delivery_manifest(artifact_dir: Path) -> dict[str, Any]:
    for name in ["delivery_manifest.json", "gapp_manifest.json", "package_run_manifest.json"]:
        path = artifact_dir / name
        data = read_json(path)
        if data:
            data["_source_path"] = str(path)
            return data
    return {}


def source_inventory(artifact_dir: Path, files: list[Path], text_blob: str) -> dict[str, Any]:
    lib_dart = [p for p in files if p.suffix == ".dart" and "lib" in p.relative_to(artifact_dir).parts]
    test_dart = [p for p in files if p.suffix == ".dart" and ("test" in p.relative_to(artifact_dir).parts or p.name.endswith("_test.dart"))]
    feature_modules = set()
    depth_hits: Counter[str] = Counter()
    for path in lib_dart:
        rel_parts = path.relative_to(artifact_dir).parts
        if "lib" in rel_parts:
            idx = rel_parts.index("lib")
            if idx + 1 < len(rel_parts) and rel_parts[idx + 1] != "main.dart":
                feature_modules.add(rel_parts[idx + 1])
        lower = str(path).lower() + "\n" + read_text(path, 20_000).lower()
        for term in SOURCE_DEPTH_TERMS:
            if term in lower:
                depth_hits[term] += 1
    role_module_hits = {role: any(role.rstrip("s") in str(p).lower() or role in str(p).lower() for p in lib_dart) for role in CORE_ROLES}
    status = "pass" if len(lib_dart) >= 6 and sum(role_module_hits.values()) >= 4 and len(depth_hits) >= 2 else "blocked"
    return {
        "status": status,
        "lib_dart_count": len(lib_dart),
        "test_dart_count": len(test_dart),
        "feature_module_count": len(feature_modules),
        "feature_modules": sorted(feature_modules),
        "role_module_hits": role_module_hits,
        "depth_terms": dict(depth_hits),
    }


def product_doc_inventory(artifact_dir: Path, files: list[Path], text_blob: str) -> dict[str, Any]:
    docs = [p for p in files if p.suffix.lower() in {".md", ".yaml", ".yml", ".json"}]
    hits: dict[str, list[str]] = {key: [] for key in DOC_CONTRACTS}
    for path in docs:
        rel = str(path.relative_to(artifact_dir)).lower()
        content = read_text(path, 80_000).lower()
        haystack = rel + "\n" + content
        for contract, terms in DOC_CONTRACTS.items():
            if any(term in haystack for term in terms):
                hits[contract].append(str(path.relative_to(artifact_dir)))
    missing = [key for key, values in hits.items() if not values]
    return {
        "status": "pass" if not missing else "blocked",
        "doc_count": len(docs),
        "contracts": hits,
        "missing_contracts": missing,
    }


def lineage_inventory(delivery_manifest: dict[str, Any], text_blob: str) -> dict[str, Any]:
    serialized = json.dumps(delivery_manifest, ensure_ascii=False).lower() + "\n" + text_blob.lower()[:200_000]
    has_run_id = "run_id" in serialized or "goal_id" in serialized or "package_profile" in serialized
    has_hash = "source_hash" in serialized or "sha256" in serialized or "commit" in serialized
    return {"status": "pass" if has_run_id and has_hash else "blocked", "has_run_id": has_run_id, "has_source_hash_or_sha": has_hash}


def has_build_evidence(delivery_manifest: dict[str, Any], text_blob: str) -> bool:
    evidence_text = (json.dumps(delivery_manifest, ensure_ascii=False) + "\n" + text_blob[-200_000:]).lower()
    has_analyze = "flutter_analyze" in evidence_text or "flutter analyze" in evidence_text
    has_build = "flutter_build_ios" in evidence_text or "flutter build ios" in evidence_text or "build ios" in evidence_text
    return has_analyze and has_build


def build_alignment_report(artifact_dir: Path, label: str) -> dict[str, Any]:
    runtime = load_runtime()
    files = iter_files(artifact_dir)
    text_blob = collect_text(files)
    screenshots = discover_screenshots(artifact_dir)
    review_assets = discover_review_assets(artifact_dir)
    delivery_manifest = load_delivery_manifest(artifact_dir)
    profile = infer_profile(artifact_dir, text_blob)
    package_run = runtime.build_package_run_manifest(
        package_profile=profile,
        screenshots=screenshots,
        review_assets={**review_assets, "screenshot_bindings": [{"role": s["role"], "sha256": s["sha256"]} for s in screenshots]},
        delivery_manifest=delivery_manifest,
        upstream_status=str(delivery_manifest.get("status") or delivery_manifest.get("verdict") or "unknown"),
    )
    coverage = role_coverage(text_blob, screenshots)
    source = source_inventory(artifact_dir, files, text_blob)
    product_docs = product_doc_inventory(artifact_dir, files, text_blob)
    lineage = lineage_inventory(delivery_manifest, text_blob)
    blockers: list[dict[str, Any]] = list(package_run["package_run_gate"].get("blockers", []))

    for role, flags in coverage.items():
        if not flags["text"]:
            blockers.append({"code": "missing_role_text_coverage", "severity": "P1", "field": role, "message": f"No textual evidence for {role}."})
    if len(screenshots) < 4:
        blockers.append({"code": "missing_four_screenshot_preview", "severity": "P0", "field": "evidence_pack.screenshots", "message": "Expected four iOS preview screenshots."})
    review_blob = "\n".join(str(v) for v in review_assets.values()).lower()
    stale = sorted(term for term in STALE_TERMS if term in review_blob and term not in profile["domain_terms"])
    if stale:
        blockers.append({"code": "stale_asset_terms", "severity": "P0", "field": "review_assets", "message": ", ".join(stale)})
    if not has_build_evidence(delivery_manifest, text_blob):
        blockers.append({"code": "missing_build_evidence", "severity": "P1", "field": "build_evidence", "message": "No explicit flutter analyze + iOS build evidence found."})
    if source["status"] != "pass":
        blockers.append({"code": "source_repo_too_thin", "severity": "P0", "field": "source_repo", "message": "Source tree lacks modular feature/source-depth evidence for A-package parity."})
    if product_docs["status"] != "pass":
        blockers.append({"code": "product_docs_incomplete", "severity": "P0", "field": "product_docs", "message": "Missing product-document contracts: " + ", ".join(product_docs["missing_contracts"])})
    if lineage["status"] != "pass":
        blockers.append({"code": "missing_single_lineage", "severity": "P1", "field": "lineage", "message": "Package docs/evidence do not expose shared run_id/source hash or sha refs."})

    # De-duplicate repeated blockers while preserving order.
    seen: set[tuple[str, str | None]] = set()
    deduped: list[dict[str, Any]] = []
    for item in blockers:
        key = (str(item.get("code")), str(item.get("field")))
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    blockers = deduped
    status = "pass" if not blockers else "blocked"
    contracts = {
        "PackageProfile": {
            "status": "pass",
            "display_name": package_run["package_profile"]["display_name"],
            "lane": package_run["package_profile"]["lane"],
            "domain_terms": profile["domain_terms"],
        },
        "PackagePipeline": {
            "status": "pass" if source["status"] == product_docs["status"] == lineage["status"] == "pass" else "blocked",
            "artifact_dir": str(artifact_dir),
            "delivery_manifest_source": delivery_manifest.get("_source_path"),
            "source_inventory": source,
            "product_docs": product_docs,
            "lineage": lineage,
        },
        "EvidencePack": {
            "status": "pass" if len(screenshots) >= 4 and not stale and has_build_evidence(delivery_manifest, text_blob) else "blocked",
            "screenshot_count": len(screenshots),
            "screenshots": screenshots,
            "review_asset_files_present": {k: bool(v) for k, v in review_assets.items()},
        },
        "LearningLoop": {
            "status": "ready" if blockers else "no_action_needed",
            "next_actions": learning_actions(blockers),
        },
    }
    return {
        "schema_version": "gapp-package-alignment-audit.v2",
        "created_at": now(),
        "label": label,
        "status": status,
        "artifact_dir": str(artifact_dir),
        "contracts": contracts,
        "role_coverage": coverage,
        "blockers": blockers,
        "blocker_count": len(blockers),
        "package_run_gate": package_run["package_run_gate"],
    }


def learning_actions(blockers: list[dict[str, Any]]) -> list[str]:
    codes = {str(item.get("code")) for item in blockers}
    actions: list[str] = []
    if "source_repo_too_thin" in codes:
        actions.append("Generate modular feature source, domain model/service/provider layers, and test/smoke hooks before A-package pass.")
    if "product_docs_incomplete" in codes:
        actions.append("Emit PRD/AppSpec, feature matrix, blueprint, test matrix, delivery checklist, and compliance/material tracker refs.")
    if "missing_four_screenshot_preview" in codes or "simulator_screenshot_count_too_low" in codes:
        actions.append("Require simulator screenshot capture/readback before delivery pass.")
    if "stale_asset_terms" in codes or "stale_review_asset_domain" in codes:
        actions.append("Regenerate review assets from normalized PackageProfile and screenshot bindings.")
    if "missing_build_evidence" in codes:
        actions.append("Persist flutter analyze/build logs into delivery manifest before packaging.")
    if "missing_single_lineage" in codes:
        actions.append("Bind PackageProfile, source, screenshots, review assets, and delivery manifest with run_id/source hash.")
    if "missing_role_text_coverage" in codes:
        actions.append("Backfill role coverage matrix for Dashboard/Agenda/Packing/Expenses.")
    return actions or ["No blockers detected; keep audit as delivery readback evidence."]


def markdown_report(report: dict[str, Any]) -> str:
    pipeline = report["contracts"]["PackagePipeline"]
    lines = [
        f"# Package Alignment Audit — {report['label']}",
        "",
        f"- Status: `{report['status']}`",
        f"- Artifact: `{report['artifact_dir']}`",
        f"- Blockers: {report['blocker_count']}",
        "",
        "## Contracts",
    ]
    for name, payload in report["contracts"].items():
        lines.append(f"- **{name}**: `{payload.get('status')}`")
    lines.extend(["", "## Source / product docs"])
    src = pipeline["source_inventory"]
    docs = pipeline["product_docs"]
    lines.append(f"- Source: status={src['status']} lib_dart={src['lib_dart_count']} tests={src['test_dart_count']} modules={src['feature_module_count']} depth_terms={sorted(src['depth_terms'])}")
    lines.append(f"- Product docs: status={docs['status']} docs={docs['doc_count']} missing={docs['missing_contracts']}")
    lines.append(f"- Lineage: {pipeline['lineage']}")
    lines.extend(["", "## Role Coverage"])
    for role, flags in report["role_coverage"].items():
        lines.append(f"- {role}: text={flags['text']} screenshot={flags['screenshot']}")
    lines.extend(["", "## Blockers"])
    if report["blockers"]:
        for item in report["blockers"]:
            lines.append(f"- `{item.get('code')}` ({item.get('severity')}): {item.get('message')}")
    else:
        lines.append("- none")
    lines.extend(["", "## LearningLoop next actions"])
    for action in report["contracts"]["LearningLoop"]["next_actions"]:
        lines.append(f"- {action}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit gapp/autoByA package full-chain alignment")
    parser.add_argument("artifact_dir", help="Artifact directory to audit")
    parser.add_argument("--label", default="artifact", help="Report label")
    parser.add_argument("--output-dir", required=True, help="Where package_alignment_report.{json,md} is written")
    parser.add_argument("--summary-json", action="store_true", help="Print summary JSON")
    args = parser.parse_args()

    artifact_dir = Path(args.artifact_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report = build_alignment_report(artifact_dir, args.label)
    json_path = output_dir / "package_alignment_report.json"
    md_path = output_dir / "package_alignment_report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(markdown_report(report), encoding="utf-8")
    summary = {"status": report["status"], "blocker_count": report["blocker_count"], "json": str(json_path), "md": str(md_path)}
    if args.summary_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"Package alignment audit status: {summary['status']} blockers={summary['blocker_count']}")
        print(summary["json"])


if __name__ == "__main__":
    main()
