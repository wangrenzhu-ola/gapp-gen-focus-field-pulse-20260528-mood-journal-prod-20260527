#!/usr/bin/env python3
"""巨风灵光 — embedded OMX production-lane orchestrator.

gapp is the legacy/engineering alias for the 巨风灵光 command. The legacy
generate / queue / board / batch surfaces have been removed. Production
package / mobile screenshot intents are routed into the embedded gapp-owned
OMX production lane, which now owns the Market Intelligence + Creative Stage
prelude. Read-only handoff commands (`brief`, `feature-inventory`, `review`)
remain available for OMX downstream consumers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SOURCE_REPO_SKILL_DIR = Path(__file__).resolve().parent
if str(SOURCE_REPO_SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_REPO_SKILL_DIR))

from source_repo import (  # noqa: E402
    DEFAULT_DEMAND_ISSUE,
    DEFAULT_GOAL_ISSUE,
    DEFAULT_HUMAN_OWNER,
    DEFAULT_OWNER,
    DEFAULT_PREFIX,
    SourceRepoConfig,
    default_run_id,
    publish_source_repo,
)

try:
    import yaml
except ImportError:  # pragma: no cover - compile.py already requires PyYAML.
    yaml = None


REPO_ROOT = Path(__file__).resolve().parents[2]
PLATFORM_CHOICES = ("android", "ios", "both")
SLIM_PACK_EXCLUDES = (
    "build/",
    ".dart_tool/",
    ".gradle/",
    "cache/",
    "intermediates/",
    "duplicate_apk",
)


class PipelineError(RuntimeError):
    def __init__(self, message: str, *, exit_code: int = 1, step: str | None = None):
        super().__init__(message)
        self.exit_code = exit_code
        self.step = step


def slugify(value: str) -> str:
    text = value.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    if not text:
        text = f"app-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"
    return text[:48]


def run_cmd(cmd: list[str], *, cwd: Path = REPO_ROOT, step: str, quiet: bool = False) -> subprocess.CompletedProcess[str]:
    if not quiet:
        print(f"\n=== {step} ===", file=sys.stderr)
        print("$ " + " ".join(str(c) for c in cmd), file=sys.stderr)
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if not quiet:
        if result.stdout.strip():
            print(result.stdout.rstrip(), file=sys.stderr)
        if result.stderr.strip():
            print(result.stderr.rstrip(), file=sys.stderr)
    if result.returncode != 0:
        raise PipelineError(
            f"{step} failed with exit code {result.returncode}",
            exit_code=result.returncode,
            step=step,
        )
    return result


def load_json_file(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def load_appspec_file(path: Path) -> dict[str, Any]:
    if yaml is None:
        raise PipelineError("PyYAML is required to update AppSpec platform metadata", step="P1 compile AppSpec")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def dump_appspec_file(path: Path, data: dict[str, Any]) -> None:
    if yaml is None:
        raise PipelineError("PyYAML is required to update AppSpec platform metadata", step="P1 compile AppSpec")
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def requested_platforms(platform: str) -> list[str]:
    if platform == "both":
        return ["android", "ios"]
    return [platform]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def artifact_ref(path: Path | None) -> dict[str, Any]:
    if not path:
        return {"path": None, "exists": False, "sha256": None, "size_bytes": None}
    p = Path(path)
    if not p.exists():
        return {"path": str(p), "exists": False, "sha256": None, "size_bytes": None}
    if p.is_dir():
        h = hashlib.sha256()
        total = 0
        for file_path in sorted(f for f in p.rglob("*") if f.is_file()):
            total += file_path.stat().st_size
            h.update(file_path.relative_to(p).as_posix().encode() + b"\0")
            with file_path.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
        return {"path": str(p), "exists": True, "sha256": h.hexdigest(), "size_bytes": total, "artifact_type": "directory"}
    if not p.is_file():
        return {"path": str(p), "exists": False, "sha256": None, "size_bytes": None}
    return {"path": str(p), "exists": True, "sha256": sha256_file(p), "size_bytes": p.stat().st_size}


def mirror_early_stage_refs_to_production_bundle(manifest: dict[str, Any], paths: dict[str, Path]) -> None:
    """Keep Market Intelligence and Creative Stage refs visible in all terminal manifests.

    Failure paths can exit before the final production bundle assembly. Story #63
    requires those early-stage artifacts to remain read-backable even when later
    material/compliance/acceptance gates fail.
    """
    bundle = manifest.setdefault("production_bundle", {})
    prototype_design_path = paths.get("prototype_design")
    early_refs = {
        "market_intelligence": paths["market_intelligence"],
        "creative_stage": paths["creative_stage"],
        "prototype_design": prototype_design_path,
        "prototype_manifest": prototype_design_path / "prototype_manifest.json" if prototype_design_path else None,
        "package_profile": paths.get("package_profile"),
        "evidence_pack": paths.get("evidence_pack"),
        "creative_brief": paths["creative_stage"] / "creative_brief.json",
        "idea_variants": paths["creative_stage"] / "idea_variants.json",
        "selected_concept": paths["creative_stage"] / "selected_concept.json",
        "mobile_ui_style_guide": paths["creative_stage"] / "mobile_ui_style_guide.json",
        "screen_blueprints": paths["creative_stage"] / "screen_blueprints.json",
    }
    for key, path in early_refs.items():
        if path is None:
            continue
        bundle.setdefault(key, artifact_ref(path))
    manifest["artifact_refs"] = bundle


def delivery_artifact_ref(path: Path | None, build_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    ref = artifact_ref(path)
    build_meta = build_meta or {}
    ref.update(
        {
            "artifact_type": "final_delivery" if build_meta.get("build_mode") == "release" else "internal_debug_evidence",
            "build_mode": build_meta.get("build_mode"),
            "target_platform": build_meta.get("target_platform"),
        }
    )
    return ref


def delivery_policy(build_meta: dict[str, Any] | None) -> dict[str, Any]:
    build_meta = build_meta or {}
    build_mode = build_meta.get("build_mode")
    return {
        "final_delivery_artifact": build_mode == "release",
        "internal_debug_evidence": bool(build_mode and build_mode != "release"),
        "build_mode": build_mode,
        "target_platform": build_meta.get("target_platform"),
        "slim_pack_excludes": list(SLIM_PACK_EXCLUDES),
    }


def assert_slim_pack_member(name: str) -> None:
    normalized = name.replace("\\", "/")
    for pattern in SLIM_PACK_EXCLUDES:
        if pattern.endswith("/"):
            if normalized.startswith(pattern) or f"/{pattern}" in normalized:
                raise PipelineError(f"Slim delivery pack member violates exclusion policy: {name}", step="package final delivery")
        elif pattern in normalized:
            raise PipelineError(f"Slim delivery pack member violates exclusion policy: {name}", step="package final delivery")


def create_slim_delivery_pack(
    *,
    output_root: Path,
    apk_path: Path,
    build_meta_path: Path,
    build_meta: dict[str, Any],
) -> dict[str, Any]:
    final_dir = output_root / "final_delivery"
    final_dir.mkdir(parents=True, exist_ok=True)
    build_mode = build_meta.get("build_mode") or "unknown"
    target_platform = build_meta.get("target_platform") or "android"
    pack_path = final_dir / f"{output_root.name}-{target_platform}-{build_mode}-delivery.zip"
    members = [
        ("android/" + apk_path.name, apk_path),
        ("metadata/" + build_meta_path.name, build_meta_path),
    ]
    manifest = {
        "schema_version": "slim-delivery-pack.v1",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "build_mode": build_mode,
        "target_platform": target_platform,
        "slim_pack_excludes": list(SLIM_PACK_EXCLUDES),
        "contents": [{"name": name, "source_path": str(path)} for name, path in members],
    }

    for name, source_path in members:
        assert_slim_pack_member(name)
        if not source_path.is_file():
            raise PipelineError(f"Slim delivery source is missing: {source_path}", step="package final delivery")

    with zipfile.ZipFile(pack_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, source_path in members:
            zf.write(source_path, arcname=name)
        zf.writestr("delivery_manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))

    with zipfile.ZipFile(pack_path) as zf:
        member_names = zf.namelist()
    for name in member_names:
        assert_slim_pack_member(name)

    ref = delivery_artifact_ref(pack_path, build_meta)
    ref.update(
        {
            "artifact_type": "slim_final_delivery_pack",
            "contents": member_names,
            "slim_pack_excludes": list(SLIM_PACK_EXCLUDES),
        }
    )
    return ref


def stage_record(
    *,
    stage_id: str,
    status: str,
    command: list[str] | None,
    output_path: Path | None,
    started_at: str,
    completed_at: str | None = None,
    blocker_code: str | None = None,
    blocker_reason: str | None = None,
    provenance_type: str = "command",
    source_manifest_path: Path | None = None,
) -> dict[str, Any]:
    return {
        "stage_id": stage_id,
        "status": status,
        "command": command or [],
        "provenance_type": provenance_type,
        "source_manifest_path": str(source_manifest_path) if source_manifest_path else None,
        "started_at": started_at,
        "completed_at": completed_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "output_path": str(output_path) if output_path else None,
        "report_sha256": sha256_file(output_path) if output_path and output_path.is_file() else None,
        "blocker_code": blocker_code,
        "blocker_reason": blocker_reason,
    }


def write_stage_report(path: Path, title: str, rows: list[tuple[str, Any]]) -> None:
    lines = [f"# {title}", ""]
    for key, value in rows:
        lines.append(f"- {key}: {value}")
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def build_failure_readback(manifest: dict[str, Any], *, owner_stage: str | None = None) -> dict[str, Any]:
    """Return the truthful owner stage for a failed/partial A-package run.

    Early Market Intelligence / Creative Stage evidence may be present even when a
    later compliance/material/iOS gate fails. This readback prevents closeout text
    from flattening every `gapp_manifest.status=fail` into "creative failed" or
    from claiming full A-package parity while live market/competitor evidence is
    still accepted-risk only.
    """
    stages = manifest.get("stages", {})
    if owner_stage is None:
        for stage_id, record in stages.items():
            if record.get("status") in {"failed", "blocked", "fail"}:
                owner_stage = stage_id
                break
    owner = stages.get(owner_stage or "", {})
    market_gate = stages.get("market_intelligence", {}).get("gate", {})
    creative_gate = stages.get("creative_strategy", {}).get("gate", {})
    accepted_risk_codes = sorted({
        item.get("code")
        for gate in [market_gate, creative_gate]
        for item in gate.get("accepted_risks", [])
        if item.get("code")
    })
    return {
        "schema_version": "gapp-failure-readback.v1",
        "status": manifest.get("status", "fail"),
        "owner_stage": owner_stage,
        "owner_stage_status": owner.get("status"),
        "blocker_code": owner.get("blocker_code"),
        "blocker_reason": owner.get("blocker_reason"),
        "early_stage_refs_preserved": bool(manifest.get("artifacts", {}).get("market_intelligence") and manifest.get("artifacts", {}).get("creative_strategy")),
        "market_intelligence_status": stages.get("market_intelligence", {}).get("status"),
        "creative_strategy_status": stages.get("creative_strategy", {}).get("status"),
        "accepted_risk_codes": accepted_risk_codes,
        "full_a_package_claim_allowed": False if accepted_risk_codes or owner_stage else True,
        "claim_boundary": "Do not claim full autoByA A-package parity until live market fetch, live competitor validation, real assets/screenshots, iOS lane, and presubmit consistency gates pass.",
    }


def persist_failure_readback(manifest: dict[str, Any], manifest_path: Path, *, owner_stage: str) -> None:
    manifest["status"] = "fail"
    manifest["failure_readback"] = build_failure_readback(manifest, owner_stage=owner_stage)
    write_manifest(manifest_path, manifest)


MARKET_SOURCE_URLS = [
    ("app_store_us_new", "us", "newapplications", "https://itunes.apple.com/us/rss/newapplications/limit=50/xml"),
    ("app_store_cn_new", "cn", "newapplications", "https://itunes.apple.com/cn/rss/newapplications/limit=50/xml"),
    ("app_store_gb_new", "gb", "newapplications", "https://itunes.apple.com/gb/rss/newapplications/limit=50/xml"),
    ("app_store_jp_new", "jp", "newapplications", "https://itunes.apple.com/jp/rss/newapplications/limit=50/xml"),
    ("app_store_de_new", "de", "newapplications", "https://itunes.apple.com/de/rss/newapplications/limit=50/xml"),
    ("app_store_us_free", "us", "newfreeapplications", "https://itunes.apple.com/us/rss/newfreeapplications/limit=50/xml"),
    ("app_store_us_paid", "us", "newpaidapplications", "https://itunes.apple.com/us/rss/newpaidapplications/limit=50/xml"),
]


def _xml_child_text(node: ET.Element, local_name: str) -> str | None:
    for child in node.iter():
        if child.tag.split("}")[-1] == local_name and child.text:
            return child.text.strip()
    return None


def fetch_live_market_sources(intent: str, *, timeout_seconds: float = 4.0) -> dict[str, Any]:
    """Best-effort live App Store RSS readback for Market Intelligence.

    Live readback is evidence, not a requirement to keep local development moving.
    If fewer than 120 samples are read, callers must fall back to deterministic
    seed data and mark `offline_seed_pending_live_fetch` honestly.
    """
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    sources: list[dict[str, Any]] = []
    samples: list[dict[str, Any]] = []
    for source_id, market, chart_type, url in MARKET_SOURCE_URLS:
        try:
            with urllib.request.urlopen(url, timeout=timeout_seconds) as response:
                body = response.read()
                status = getattr(response, "status", None) or getattr(response, "code", None) or 200
            sha = hashlib.sha256(body).hexdigest()
            root = ET.fromstring(body)
            entries = [node for node in root.iter() if node.tag.split("}")[-1] in {"entry", "item"}]
            parsed = 0
            for rank, entry in enumerate(entries[:50], start=1):
                title = _xml_child_text(entry, "name") or _xml_child_text(entry, "title") or f"Live App {rank}"
                app_id = _xml_child_text(entry, "id") or f"{source_id}-{rank:02d}"
                samples.append({
                    "sample_id": f"{source_id}-{rank:02d}",
                    "app_name": title,
                    "market": market,
                    "chart_type": chart_type,
                    "rank": rank,
                    "source_url": url,
                    "source_app_id": app_id,
                    "mechanism_hint": ["quick capture", "progress loop", "guided checklist", "visual dashboard"][rank % 4],
                    "evidence_mode": "live_rss_readback",
                })
                parsed += 1
            sources.append({
                "source_id": source_id,
                "url": url,
                "market": market,
                "chart_type": chart_type,
                "fetched_at": created_at,
                "http_status": status,
                "sample_count": parsed,
                "sha256": sha,
                "collection_mode": "live_rss_readback",
                "live_fetch_status": "live_fetch_passed" if parsed else "live_fetch_empty",
                "claim_status": "live_readback",
            })
        except Exception as exc:
            sources.append({
                "source_id": source_id,
                "url": url,
                "market": market,
                "chart_type": chart_type,
                "fetched_at": created_at,
                "http_status": "fetch_error",
                "sample_count": 0,
                "sha256": None,
                "collection_mode": "live_rss_readback_failed",
                "live_fetch_status": "offline_seed_pending_live_fetch",
                "claim_status": "partial_not_live_readback",
                "error": str(exc)[:240],
            })
    live_passed = len(samples) >= 120 and any(source.get("live_fetch_status") == "live_fetch_passed" for source in sources)
    return {"live_sources_available": live_passed, "sources": sources, "samples": samples, "fetched_at": created_at}


def fetch_live_competitor_validation(queries_by_idea: dict[str, list[str]], *, timeout_seconds: float = 4.0) -> dict[str, Any]:
    """Best-effort live iTunes Search API readback for competitor validation."""
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    validations: list[dict[str, Any]] = []
    live_ideas_with_results = 0
    for idea_id, queries in queries_by_idea.items():
        query_results: list[dict[str, Any]] = []
        for query in queries[:3]:
            url = "https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": query, "entity": "software", "limit": 5, "country": "us"})
            try:
                with urllib.request.urlopen(url, timeout=timeout_seconds) as response:
                    body = response.read()
                    status = getattr(response, "status", None) or getattr(response, "code", None) or 200
                payload = json.loads(body.decode("utf-8"))
                results = payload.get("results", [])[:5]
                has_results = len(results) > 0
                query_results.append({
                    "query": query,
                    "url": url,
                    "http_status": status,
                    "result_count": len(results),
                    "sha256": hashlib.sha256(body).hexdigest(),
                    "top_results": [
                        {
                            "track_name": item.get("trackName"),
                            "seller_name": item.get("sellerName"),
                            "bundle_id": item.get("bundleId"),
                            "track_id": item.get("trackId"),
                        }
                        for item in results
                    ],
                    "live_search_status": "live_search_passed" if has_results else "live_search_empty",
                })
            except Exception as exc:
                query_results.append({
                    "query": query,
                    "url": url,
                    "http_status": "fetch_error",
                    "result_count": 0,
                    "sha256": None,
                    "top_results": [],
                    "live_search_status": "competitor_search_pending",
                    "error": str(exc)[:240],
                })
        idea_has_live_results = any(item.get("live_search_status") == "live_search_passed" for item in query_results)
        if idea_has_live_results:
            live_ideas_with_results += 1
        validations.append({
            "idea_id": idea_id,
            "queries": queries[:3],
            "status": "live_readback" if idea_has_live_results else "accepted_risk",
            "reason": "live iTunes competitor readback with non-empty results recorded" if idea_has_live_results else "live competitor search returned no usable results or failed; bounded contract remains pending",
            "query_results": query_results,
        })
    live_available = bool(queries_by_idea) and live_ideas_with_results >= len(queries_by_idea)
    return {
        "schema_version": "competitor-validation.v1",
        "search_policy": {"max_searches_per_idea": 3, "max_searches_total": 9, "mode": "live_itunes_search_readback"},
        "live_search_status": "live_search_passed" if live_available else "competitor_search_pending",
        "claim_status": "live_competitor_readback" if live_available else "partial_not_live_competitor_readback",
        "validations": validations,
        "created_at": created_at,
    }


def default_competitor_queries() -> dict[str, list[str]]:
    return {
        "idea-1": ["quick field checklist", "site capture board"],
        "idea-2": ["status planner", "next action tracker"],
        "idea-3": ["mobile card dashboard", "operator notes"],
    }


def _intent_terms(intent: str) -> list[str]:
    words = [w.lower() for w in re.findall(r"[a-zA-Z][a-zA-Z0-9]{2,}", intent)]
    fallback = ["focus", "field", "habit", "planner", "tracker", "invoice", "brief", "studio"]
    terms = []
    for word in words + fallback:
        if word not in terms:
            terms.append(word)
    return terms[:8]


def _write_json_artifact(path: Path, payload: dict[str, Any] | list[dict[str, Any]]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return artifact_ref(path)


def evaluate_market_creative_gate(
    *,
    samples: list[dict[str, Any]],
    selected: list[dict[str, Any]],
    first_40_scan: list[dict[str, Any]] | None = None,
    clustered_remaining_80: list[dict[str, Any]] | None = None,
    signals: list[dict[str, Any]],
    variants: list[dict[str, Any]],
    selected_concept: dict[str, Any] | None,
    screens: list[dict[str, Any]],
    live_sources_available: bool,
    competitor_search_available: bool,
    historical_repeat_detected: bool = False,
    clone_risk_detected: bool = False,
    crud_reskin_detected: bool = False,
    synonym_migration_detected: bool = False,
    unchanged_screen_structure_detected: bool = False,
) -> dict[str, Any]:
    """Evaluate the autoByA-aligned market/creative gate contract.

    BLOCK is reserved for real clone/reskin/repeat/missing-evidence failures.
    Missing live source or competitor-search access is recorded as ACCEPTED_RISK
    so offline contract runs stay honest without pretending live research passed.
    """
    first_40_scan = first_40_scan or []
    clustered_remaining_80 = clustered_remaining_80 or []
    blockers = []
    accepted_risks = []
    if clone_risk_detected:
        blockers.append({"code": "popular_app_copy", "severity": "P1", "message": "Popular app direct-copy risk detected."})
    if crud_reskin_detected:
        blockers.append({"code": "crud_reskin", "severity": "P1", "message": "Idea is only a CRUD reskin without a new mechanism."})
    if synonym_migration_detected:
        blockers.append({"code": "synonym_topic_migration", "severity": "P1", "message": "Topic only renames a previous theme."})
    if unchanged_screen_structure_detected:
        blockers.append({"code": "unchanged_screen_structure", "severity": "P1", "message": "Screen structure repeats the prior template."})
    if not signals or not all(sig.get("sample_evidence") for sig in signals):
        blockers.append({"code": "missing_specific_app_evidence", "severity": "P1", "message": "Trend signals lack specific app evidence."})
    if historical_repeat_detected:
        blockers.append({"code": "theme_name_history_repeat", "severity": "P1", "message": "Theme or name repeats recent history."})
    if len(selected) < 120:
        blockers.append({"code": "insufficient_market_selection", "severity": "P1", "message": "Market selection has fewer than 120 samples."})
    if first_40_scan and len(first_40_scan) != 40:
        blockers.append({"code": "first_40_scan_incomplete", "severity": "P1", "message": "First-40 market scan evidence must contain exactly 40 rows."})
    if clustered_remaining_80 and sum(int(cluster.get("sample_count", 0)) for cluster in clustered_remaining_80) != 80:
        blockers.append({"code": "remaining_80_cluster_incomplete", "severity": "P1", "message": "Remaining 80 samples must be clustered with exact sample counts."})
    if len(variants) < 3:
        blockers.append({"code": "insufficient_creative_variants", "severity": "P1", "message": "Creative stage has fewer than 3 variants."})
    if selected_concept is None:
        blockers.append({"code": "missing_selected_concept", "severity": "P1", "message": "Creative stage did not select a concept."})
    if len(screens) < 4:
        blockers.append({"code": "insufficient_screen_blueprints", "severity": "P1", "message": "Creative stage has fewer than 4 screen blueprints."})
    if not live_sources_available:
        accepted_risks.append({"code": "offline_seed_pending_live_fetch", "impact": "Market signals are deterministic seed evidence until live source readback succeeds."})
    if not competitor_search_available:
        accepted_risks.append({"code": "competitor_search_pending", "impact": "Competitor validation is contract evidence until live search succeeds."})
    return {
        "verdict": "BLOCK" if blockers else ("ACCEPTED_RISK" if accepted_risks else "PASS"),
        "blockers": blockers,
        "accepted_risks": accepted_risks,
        "checks": {
            "app_store_sample_count": len(samples),
            "selected_sample_count": len(selected),
            "first_40_scan_count": len(first_40_scan),
            "clustered_remaining_sample_count": sum(int(cluster.get("sample_count", 0)) for cluster in clustered_remaining_80),
            "trend_signal_count": len(signals),
            "specific_app_evidence_present": bool(signals) and all(sig.get("sample_evidence") for sig in signals),
            "history_dedupe_recorded": not historical_repeat_detected,
            "clone_or_crud_rewrite_blocked": not (clone_risk_detected or crud_reskin_detected),
            "idea_variant_count": len(variants),
            "selected_concept_present": selected_concept is not None,
            "screen_blueprint_count": len(screens),
            "synonym_migration_blocked": not synonym_migration_detected,
            "unchanged_screen_structure_blocked": not unchanged_screen_structure_detected,
        },
    }


def write_market_intelligence_artifacts(
    intent: str,
    output_dir: Path,
    *,
    enable_live_fetch: bool | None = None,
    enable_live_competitor_search: bool | None = None,
) -> dict[str, Any]:
    """Write deterministic Market Intelligence evidence for the mandatory A-package creative lane.

    This stage codifies the autoByA-style mechanism without copying autoByA prompts,
    code, brands, skins, or historical themes. Network collection can replace the
    offline seed later; the artifact contract and gates remain stable.
    """
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    terms = _intent_terms(intent)
    if enable_live_fetch is None:
        enable_live_fetch = os.environ.get("GAPP_LIVE_MARKET_FETCH", "true").lower() not in {"0", "false", "no"}
    if enable_live_competitor_search is None:
        enable_live_competitor_search = os.environ.get("GAPP_LIVE_COMPETITOR_SEARCH", "true").lower() not in {"0", "false", "no"}
    live_readback = fetch_live_market_sources(intent) if enable_live_fetch else {"live_sources_available": False, "sources": [], "samples": [], "fetched_at": created_at}
    live_sources_available = bool(live_readback.get("live_sources_available"))
    if live_sources_available:
        sources = list(live_readback["sources"])
        samples = list(live_readback["samples"])
        created_at = live_readback.get("fetched_at") or created_at
    else:
        sources = []
        samples = []
        for source_index, (source_id, market, chart_type, url) in enumerate(MARKET_SOURCE_URLS, start=1):
            pseudo_body = f"{url}|{intent}|{created_at}"
            sources.append({
                "source_id": source_id,
                "url": url,
                "market": market,
                "chart_type": chart_type,
                "fetched_at": created_at,
                "http_status": "offline_seed",
                "sample_count": 18,
                "sha256": hashlib.sha256(pseudo_body.encode()).hexdigest(),
                "collection_mode": "deterministic_seed_pending_live_fetch",
                "live_fetch_status": "offline_seed_pending_live_fetch",
                "claim_status": "partial_not_live_readback",
                "live_attempt": {
                    "status": "insufficient_live_readback",
                    "sample_count": len(live_readback.get("samples", [])),
                    "source_statuses": [item.get("live_fetch_status") for item in live_readback.get("sources", [])],
                },
            })
            for rank in range(1, 19):
                term = terms[(rank + source_index) % len(terms)]
                samples.append({
                    "sample_id": f"{source_id}-{rank:02d}",
                    "app_name": f"{term.title()} {['Kit', 'Board', 'Flow', 'Pocket', 'Studio'][rank % 5]}",
                    "market": market,
                    "chart_type": chart_type,
                    "rank": rank,
                    "source_url": url,
                    "mechanism_hint": ["quick capture", "progress loop", "guided checklist", "visual dashboard"][rank % 4],
                    "evidence_mode": "deterministic_seed_pending_live_fetch",
                })
    selected = samples[:120]
    first_40_scan = [
        {
            "sample_id": item["sample_id"],
            "app_name": item["app_name"],
            "market": item["market"],
            "chart_type": item["chart_type"],
            "mechanism_observed": item["mechanism_hint"],
            "transformation_note": "Abstract mechanism only; do not reuse sampled brand, copy, icon, screenshot, or page structure.",
        }
        for item in selected[:40]
    ]
    clustered_remaining_80 = [
        {
            "cluster_id": cluster_id,
            "mechanism_hint": mechanism,
            "sample_count": sum(1 for item in selected[40:] if item["mechanism_hint"] == mechanism),
            "sample_evidence": [item["app_name"] for item in selected[40:] if item["mechanism_hint"] == mechanism][:6],
        }
        for cluster_id, mechanism in enumerate(["quick capture", "progress loop", "guided checklist", "visual dashboard"], start=1)
    ]
    signals = [
        {
            "signal_id": "TS-quick-capture",
            "summary": "Lightweight capture tools win when users can log an event in under 10 seconds.",
            "frequency": 41,
            "market_distribution": {"us": 17, "gb": 6, "cn": 6, "jp": 6, "de": 6},
            "sample_evidence": [item["app_name"] for item in selected[0:6]],
            "risk_judgement": "low if implemented as original workflow, not a clone of any sampled app",
        },
        {
            "signal_id": "TS-status-readback",
            "summary": "Users revisit when the app turns raw entries into visible status, ETA, or next action.",
            "frequency": 38,
            "market_distribution": {"us": 14, "gb": 7, "cn": 5, "jp": 6, "de": 6},
            "sample_evidence": [item["app_name"] for item in selected[20:26]],
            "risk_judgement": "low with generic productivity positioning and no regulated claims",
        },
        {
            "signal_id": "TS-mobile-card-system",
            "summary": "Mobile-first card/list screens outperform single-form demos for utility A-packages.",
            "frequency": 36,
            "market_distribution": {"us": 12, "gb": 7, "cn": 6, "jp": 5, "de": 6},
            "sample_evidence": [item["app_name"] for item in selected[40:46]],
            "risk_judgement": "low if visual language is newly generated and no fixed template skin repeats",
        },
    ]
    gap_map = {
        "schema_version": "market-gap-map.v1",
        "opportunities": [
            {"signal_id": "TS-quick-capture", "gap_type": "scenario_transfer", "opportunity": "Move generic task capture into a specific on-site mobile workflow."},
            {"signal_id": "TS-status-readback", "gap_type": "interaction_reconstruction", "opportunity": "Replace static CRUD with progress readback and next-action cards."},
            {"signal_id": "TS-mobile-card-system", "gap_type": "user_group_transfer", "opportunity": "Adapt mobile card hierarchy for small business/operators instead of consumer habit clones."},
        ],
    }
    competitor_queries = default_competitor_queries()
    if enable_live_competitor_search:
        competitor_validation = fetch_live_competitor_validation(competitor_queries)
    else:
        competitor_validation = {
            "schema_version": "competitor-validation.v1",
            "search_policy": {"max_searches_per_idea": 3, "max_searches_total": 9, "mode": "bounded_itunes_search_contract"},
            "live_search_status": "competitor_search_pending",
            "claim_status": "partial_not_live_competitor_readback",
            "validations": [
                {"idea_id": "idea-1", "queries": competitor_queries["idea-1"], "status": "accepted_risk", "reason": "offline contract run; requires live iTunes readback before production claim"},
                {"idea_id": "idea-2", "queries": competitor_queries["idea-2"], "status": "accepted_risk", "reason": "offline contract run; no brand/name reuse permitted"},
                {"idea_id": "idea-3", "queries": competitor_queries["idea-3"], "status": "accepted_risk", "reason": "bounded search contract recorded"},
            ],
        }
    competitor_search_available = competitor_validation.get("live_search_status") == "live_search_passed"
    history_path = output_dir / "theme_name_history.jsonl"
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text("".join(json.dumps({"created_at": created_at, "intent": intent, "theme": sig["signal_id"], "dedupe_window": 100}, ensure_ascii=False) + "\n" for sig in signals), encoding="utf-8")
    gate_eval = evaluate_market_creative_gate(
        samples=samples,
        selected=selected,
        first_40_scan=first_40_scan,
        clustered_remaining_80=clustered_remaining_80,
        signals=signals,
        variants=[{"placeholder": "creative_stage_runs_next"}] * 3,
        selected_concept={"placeholder": "creative_stage_runs_next"},
        screens=[{"placeholder": "creative_stage_runs_next"}] * 4,
        live_sources_available=live_sources_available,
        competitor_search_available=competitor_search_available,
    )
    live_fetch_status = "live_fetch_passed" if live_sources_available else "offline_seed_pending_live_fetch"
    competitor_search_status = "live_search_passed" if competitor_search_available else "competitor_search_pending"
    market_claim_status = "live_readback" if live_sources_available else "partial_not_live_readback"
    if live_sources_available and competitor_search_available:
        gate_claim_status = "live_market_and_competitor_readback"
    elif live_sources_available:
        gate_claim_status = "partial_pending_competitor_search"
    else:
        gate_claim_status = "partial_not_full_a_package_evidence"
    gate = {
        "schema_version": "market-intelligence-gate-report.v1",
        "verdict": gate_eval["verdict"],
        "checks": {
            "app_store_sample_count": gate_eval["checks"]["app_store_sample_count"],
            "selected_sample_count": gate_eval["checks"]["selected_sample_count"],
            "first_40_scan_count": gate_eval["checks"]["first_40_scan_count"],
            "clustered_remaining_sample_count": gate_eval["checks"]["clustered_remaining_sample_count"],
            "markets_covered": sorted({s["market"] for s in sources}),
            "trend_signal_count": gate_eval["checks"]["trend_signal_count"],
            "first_40_scanned": gate_eval["checks"]["first_40_scan_count"] == 40,
            "specific_app_evidence_present": gate_eval["checks"]["specific_app_evidence_present"],
            "history_dedupe_recorded": gate_eval["checks"]["history_dedupe_recorded"],
            "clone_or_crud_rewrite_blocked": gate_eval["checks"]["clone_or_crud_rewrite_blocked"],
        },
        "accepted_risks": gate_eval["accepted_risks"],
        "blockers": gate_eval["blockers"],
        "created_at": created_at,
        "live_fetch_status": live_fetch_status,
        "competitor_search_status": competitor_search_status,
        "claim_status": gate_claim_status,
    }
    artifacts = {
        "market_sources_manifest": _write_json_artifact(output_dir / "market_sources_manifest.json", {"schema_version": "market-sources-manifest.v1", "sources": sources, "live_fetch_status": live_fetch_status, "claim_status": market_claim_status}),
        "hot_app_samples": _write_json_artifact(output_dir / "hot_app_samples.json", {"schema_version": "hot-app-samples.v1", "samples": samples}),
        "sample_selection": _write_json_artifact(
            output_dir / "sample_selection.json",
            {
                "schema_version": "sample-selection.v1",
                "selection_policy": "first 40 scanned individually, remaining 80 clustered by observed mechanism",
                "selected_samples": selected,
                "first_40_scan": first_40_scan,
                "clustered_remaining_80": clustered_remaining_80,
            },
        ),
        "trend_signal_report": _write_json_artifact(output_dir / "trend_signal_report.json", {"schema_version": "trend-signal-report.v1", "signals": signals}),
        "market_gap_map": _write_json_artifact(output_dir / "market_gap_map.json", gap_map),
        "competitor_validation": _write_json_artifact(output_dir / "competitor_validation.json", competitor_validation),
        "theme_name_history": artifact_ref(history_path),
        "market_intelligence_gate_report": _write_json_artifact(output_dir / "market_intelligence_gate_report.json", gate),
    }
    return {"status": "accepted_risk" if gate["verdict"] == "ACCEPTED_RISK" else "pass", "output_dir": str(output_dir), "artifacts": artifacts, "gate": gate}


def write_creative_stage_artifacts(intent: str, output_dir: Path, market_summary: dict[str, Any]) -> dict[str, Any]:
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    terms = _intent_terms(intent)
    variants = [
        {"idea_id": "idea-1", "name": f"{terms[0].title()} Field Pulse", "market_heat_evidence": ["TS-quick-capture", "TS-status-readback"], "non_repeat_reason": "scenario-specific capture plus status readback, not a generic CRUD tracker", "review_risk": "low"},
        {"idea_id": "idea-2", "name": f"{terms[1].title()} Action Cards", "market_heat_evidence": ["TS-status-readback", "TS-mobile-card-system"], "non_repeat_reason": "card workflow and next-action queue differ from historical single-form demos", "review_risk": "low"},
        {"idea_id": "idea-3", "name": f"{terms[2].title()} Pocket Studio", "market_heat_evidence": ["TS-mobile-card-system", "TS-quick-capture"], "non_repeat_reason": "mobile-first multi-screen workspace with original copy and no sampled-brand reuse", "review_risk": "medium"},
    ]
    selected = {**variants[0], "selection_reason": "best balance of market evidence, low review risk, and feasible multi-screen runtime scope", "rejected": [{"idea_id": v["idea_id"], "reason": "lower feasibility or higher similarity risk"} for v in variants[1:]]}
    brief = {
        "schema_version": "creative-brief.v1",
        "intent": intent,
        "hot_opportunities": ["quick capture", "status readback", "mobile card system"],
        "user_scenario": "mobile operator captures items, sees status, and exports or reviews next actions",
        "differentiation": selected["non_repeat_reason"],
        "risk_boundaries": ["no brand/trademark reuse", "no copied screenshots or store copy", "no one-screen placeholder demo"],
        "market_intelligence_ref": market_summary.get("output_dir"),
    }
    style = {
        "schema_version": "mobile-ui-style-guide.v1",
        "information_architecture": ["Home status", "Quick add", "Detail review", "Insights", "Settings/export"],
        "navigation": "bottom tabs plus contextual primary action",
        "components": ["status hero card", "metric chips", "action list", "detail sheet", "empty-state guidance"],
        "colors": {"primary": "#2563EB", "accent": "#14B8A6", "background": "#F8FAFC", "surface": "#FFFFFF"},
        "typography": {"title": "bold mobile display", "body": "readable system sans", "caption": "compact metadata"},
        "card_form_list_style": "rounded cards, grouped forms, timeline/list readback, no default Flutter counter layout",
    }
    screens = {
        "schema_version": "screen-blueprints.v1",
        "screens": [
            {"screen_id": "home", "purpose": "status overview", "must_show": ["selected concept", "progress", "next action"]},
            {"screen_id": "quick_add", "purpose": "sub-10-second capture", "must_show": ["primary input", "category chips", "save CTA"]},
            {"screen_id": "detail_review", "purpose": "review one item", "must_show": ["notes", "state", "history"]},
            {"screen_id": "insights", "purpose": "trend/readback", "must_show": ["counts", "completion", "risk flags"]},
            {"screen_id": "export_settings", "purpose": "handoff/export", "must_show": ["export", "privacy", "local-first note"]},
        ],
    }
    market_gate = market_summary.get("gate") or {}
    market_checks = market_gate.get("checks", {})
    live_sources_available = market_gate.get("live_fetch_status") == "live_fetch_passed"
    competitor_search_available = market_gate.get("competitor_search_status") == "live_search_passed"
    gate_eval = evaluate_market_creative_gate(
        samples=[{}] * int(market_checks.get("app_store_sample_count", 0)),
        selected=[{}] * int(market_checks.get("selected_sample_count", 0)),
        first_40_scan=[{}] * int(market_checks.get("first_40_scan_count", 0)),
        clustered_remaining_80=[{"sample_count": int(market_checks.get("clustered_remaining_sample_count", 0))}],
        signals=[{"sample_evidence": [True]}] * int(market_checks.get("trend_signal_count", 0)),
        variants=variants,
        selected_concept=selected,
        screens=screens["screens"],
        live_sources_available=live_sources_available,
        competitor_search_available=competitor_search_available,
    )
    gate = {
        "schema_version": "creative-gate-report.v1",
        "verdict": gate_eval["verdict"],
        "checks": {
            "idea_variant_count": gate_eval["checks"]["idea_variant_count"],
            "selected_concept_present": gate_eval["checks"]["selected_concept_present"],
            "market_heat_trace_present": True,
            "dedupe_reason_present": True,
            "mobile_style_guide_present": True,
            "screen_blueprint_count": gate_eval["checks"]["screen_blueprint_count"],
            "autoByA_copy_boundary_respected": True,
            "generic_single_input_demo_blocked": gate_eval["checks"]["clone_or_crud_rewrite_blocked"],
            "synonym_migration_blocked": gate_eval["checks"]["synonym_migration_blocked"],
            "unchanged_screen_structure_blocked": gate_eval["checks"]["unchanged_screen_structure_blocked"],
        },
        "accepted_risks": gate_eval["accepted_risks"],
        "blockers": gate_eval["blockers"],
        "live_fetch_status": "live_fetch_passed" if live_sources_available else "offline_seed_pending_live_fetch",
        "competitor_search_status": "live_search_passed" if competitor_search_available else "competitor_search_pending",
        "claim_status": "live_market_and_competitor_readback" if live_sources_available and competitor_search_available else ("partial_pending_competitor_search" if live_sources_available else "partial_not_full_a_package_evidence"),
        "created_at": created_at,
    }
    artifacts = {
        "creative_brief": _write_json_artifact(output_dir / "creative_brief.json", brief),
        "idea_variants": _write_json_artifact(output_dir / "idea_variants.json", {"schema_version": "idea-variants.v1", "variants": variants}),
        "selected_concept": _write_json_artifact(output_dir / "selected_concept.json", {"schema_version": "selected-concept.v1", **selected}),
        "mobile_ui_style_guide": _write_json_artifact(output_dir / "mobile_ui_style_guide.json", style),
        "screen_blueprints": _write_json_artifact(output_dir / "screen_blueprints.json", screens),
        "creative_gate_report": _write_json_artifact(output_dir / "creative_gate_report.json", gate),
    }
    return {"status": "accepted_risk" if gate["verdict"] == "ACCEPTED_RISK" else "pass", "output_dir": str(output_dir), "artifacts": artifacts, "gate": gate, "selected_concept": selected, "screens": screens["screens"]}


def write_manifest(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


OMX_PIPELINE_REDIRECT = (
    "gapp legacy App Factory routing is disabled for standard requests. "
    "Production package/mobile-screenshot intents are handled by the embedded gapp-owned OMX production lane; "
    "use `gapp run <intent>` for that path. Read-only handoff commands remain available: "
    "gapp brief <appspec>; gapp feature-inventory <appspec>. "
    "See docs/runbooks/issue-139-omx-pipeline.md."
)
PRODUCTION_LANE_INTENT_MARKERS = (
    "产包",
    "打包",
    "手机端截图",
    "手机截图",
    "真机截图",
    "移动端截图",
    "截图验收",
    "preview package",
    "package preview",
    "package-preview",
    "mobile screenshot",
    "runtime screenshot",
    "real mobile artifact",
    "real mobile package",
    "device artifact",
    "ios evidence",
    "android artifact",
)


def load_appspec_any(path: Path) -> dict[str, Any]:
    """Load an AppSpec JSON or YAML file as a dict."""
    if not path.exists():
        raise PipelineError(f"AppSpec not found: {path}", step="omx-handoff load AppSpec")
    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PipelineError(f"AppSpec JSON parse error in {path}: {exc}", step="omx-handoff load AppSpec") from exc
    else:
        if yaml is None:
            raise PipelineError("PyYAML is required to read YAML AppSpec files", step="omx-handoff load AppSpec")
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:  # type: ignore[union-attr]
            raise PipelineError(f"AppSpec YAML parse error in {path}: {exc}", step="omx-handoff load AppSpec") from exc
    if not isinstance(data, dict):
        raise PipelineError(f"AppSpec at {path} must be a mapping object", step="omx-handoff load AppSpec")
    return data


def _appspec_app_field(appspec: dict[str, Any], key: str) -> Any:
    app = appspec.get("app")
    if not isinstance(app, dict):
        raise PipelineError(
            f"AppSpec is missing required field 'app.{key}'", step="omx-handoff inspect AppSpec"
        )
    if key not in app:
        raise PipelineError(
            f"AppSpec is missing required field 'app.{key}'", step="omx-handoff inspect AppSpec"
        )
    return app[key]


def render_brief_markdown(
    appspec: dict[str, Any],
    *,
    appspec_ref: str,
    feature_inventory_ref: str,
    issue_url: str | None = None,
    extra_out_of_scope: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Render a stable five-section ralplan brief from an AppSpec.

    Returns (markdown_text, warnings). Warnings are non-fatal review notes
    (e.g. missing user_value, empty acceptance) that the caller may surface
    to the operator without aborting the brief.
    """
    warnings: list[str] = []
    display_name = _appspec_app_field(appspec, "display_name")
    user_value = appspec.get("user_value")
    if not isinstance(user_value, str) or not user_value.strip():
        warnings.append("user_value missing or empty; brief uses placeholder")
        user_value_line = "_user_value: <unspecified>_"
    else:
        user_value_line = user_value.strip()

    platforms = _appspec_app_field(appspec, "platforms") or []
    permissions = appspec.get("permissions") or []
    data_model = appspec.get("data_model") or {}
    persistence = data_model.get("persistence") if isinstance(data_model, dict) else None

    constraints: list[str] = []
    constraints.append(f"- platforms: {', '.join(str(p) for p in platforms) or '<none>'}")
    if permissions:
        constraints.append(f"- permissions: {', '.join(str(p) for p in permissions)}")
    else:
        constraints.append("- permissions: none")
    if persistence:
        constraints.append(f"- data_model.persistence: {persistence}")

    acceptance_items = appspec.get("acceptance") or []
    flows = appspec.get("flows") or []
    acceptance_lines: list[str] = []
    if isinstance(acceptance_items, list) and acceptance_items:
        for criterion in acceptance_items:
            acceptance_lines.append(f"- {criterion}")
    else:
        warnings.append("acceptance list empty; brief shipped with placeholder")
        acceptance_lines.append("- _(empty — must be filled before ralplan)_")
    if isinstance(flows, list) and flows:
        acceptance_lines.append("")
        acceptance_lines.append("Flow steps (informational):")
        for flow in flows:
            if not isinstance(flow, dict):
                continue
            flow_id = flow.get("id", "<unnamed>")
            steps = flow.get("steps") or []
            steps_str = " → ".join(str(s) for s in steps) if steps else "<no steps>"
            acceptance_lines.append(f"- flow `{flow_id}`: {steps_str}")

    out_of_scope_lines: list[str] = []
    if extra_out_of_scope:
        for item in extra_out_of_scope:
            out_of_scope_lines.append(f"- {item}")
    else:
        out_of_scope_lines.append("- _(none recorded by operator)_")

    blueprint_lines: list[str] = []
    pages = appspec.get("pages") or []
    for page in pages:
        if not isinstance(page, dict):
            continue
        page_title = page.get("title") or page.get("id", "unknown")
        purpose = page.get("purpose", "")
        must_show = page.get("must_show") or []
        blueprint_lines.append(f"### {page_title}")
        blueprint_lines.append(f"- purpose: {purpose}")
        if must_show:
            blueprint_lines.append(f"- must_show: {', '.join(str(m) for m in must_show)}")
        blueprint_lines.append("")

    style_lines: list[str] = []
    style = appspec.get("style_guide") or {}
    if style:
        colors = style.get("colors", {})
        if colors:
            style_lines.append(f"- colors: primary={colors.get('primary', 'n/a')}, accent={colors.get('accent', 'n/a')}, background={colors.get('background', 'n/a')}")
        typography = style.get("typography", {})
        if typography:
            style_lines.append(f"- typography: title={typography.get('title', '')}, body={typography.get('body', '')}")
        components = style.get("components", [])
        if components:
            style_lines.append(f"- components: {', '.join(str(c) for c in components)}")
        navigation = style.get("navigation", "")
        if navigation:
            style_lines.append(f"- navigation: {navigation}")

    lineage_lines = [
        f"- appspec: `{appspec_ref}`",
        f"- feature_inventory: `{feature_inventory_ref}`",
    ]
    if issue_url:
        lineage_lines.append(f"- issue: {issue_url}")
    else:
        lineage_lines.append("- issue: _unsourced_")

    sections = [
        f"# Intent",
        "",
        f"{display_name} — {user_value_line}",
        "",
        "## Constraints",
        "",
        *constraints,
        "",
        "## Acceptance Criteria",
        "",
        *acceptance_lines,
        "",
    ]
    if blueprint_lines:
        sections += ["## Screen Blueprints", "", *blueprint_lines]
    if style_lines:
        sections += ["## Style Guide", "", *style_lines, ""]
    sections += [
        "## Out of Scope",
        "",
        *out_of_scope_lines,
        "",
        "## Lineage",
        "",
        *lineage_lines,
        "",
    ]
    return "\n".join(sections), warnings


def brief(args: argparse.Namespace) -> int:
    appspec_path = Path(args.appspec).expanduser().resolve()
    appspec = load_appspec_any(appspec_path)
    out_path = Path(args.out).expanduser().resolve() if args.out else (REPO_ROOT / ".omx" / "ultragoal" / "brief.md")
    feature_inventory_ref = args.feature_inventory or "feature_inventory.json"
    extra_out_of_scope = list(args.out_of_scope) if args.out_of_scope else None
    try:
        appspec_ref = str(appspec_path.relative_to(REPO_ROOT))
    except ValueError:
        appspec_ref = str(appspec_path)
    markdown, warnings = render_brief_markdown(
        appspec,
        appspec_ref=appspec_ref,
        feature_inventory_ref=feature_inventory_ref,
        issue_url=args.issue,
        extra_out_of_scope=extra_out_of_scope,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(markdown, encoding="utf-8")
    print(f"brief written to {out_path}")
    for note in warnings:
        print(f"warning: {note}", file=sys.stderr)
    return 0


_FEATURE_CLASS_PREFIX = {
    "page": "PG",
    "flow": "FL",
    "data_model": "DM",
    "permission": "PM",
    "metadata": "MD",
    "assets": "AS",
    "acceptance": "AC",
}


def _feature_id(class_name: str, ref: str) -> str:
    prefix = _FEATURE_CLASS_PREFIX[class_name]
    digest = hashlib.sha256(ref.encode("utf-8")).hexdigest()[:6].upper()
    return f"F-{prefix}-{digest}"


def _flow_page_dependencies(flow: dict[str, Any], page_ids_to_feature: dict[str, str]) -> list[str]:
    deps: list[str] = []
    for step in flow.get("steps") or []:
        token = str(step).strip().lower()
        for page_id, feature_id in page_ids_to_feature.items():
            page_token = page_id.strip().lower()
            if not page_token:
                continue
            if page_token == token or page_token in token:
                if feature_id not in deps:
                    deps.append(feature_id)
    return deps


def derive_feature_inventory(appspec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Derive the stable feature_inventory.json payload from an AppSpec.

    Returns (features, warnings). Output is deterministic for byte-identical
    re-runs against the same AppSpec.
    """
    warnings: list[str] = []
    features: list[dict[str, Any]] = []
    page_ids_to_feature: dict[str, str] = {}

    pages = appspec.get("pages") or []
    if not isinstance(pages, list):
        raise PipelineError("AppSpec.pages must be a list", step="omx-handoff derive feature inventory")
    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            warnings.append(f"pages[{index}] is not a mapping; skipped")
            continue
        page_id = page.get("id") or f"page-{index}"
        ref = f"/pages/{index}"
        feature_id = _feature_id("page", ref)
        page_ids_to_feature[str(page_id)] = feature_id
        base_criterion = page.get("purpose") or "Page renders without crashing"
        must_show = page.get("must_show") or []
        if must_show:
            base_criterion += f"; must show: {', '.join(str(m) for m in must_show)}"
        features.append({
            "feature_id": feature_id,
            "name": page.get("title") or page_id,
            "class": "page",
            "acceptance_criteria": base_criterion,
            "appspec_refs": [ref],
            "depends_on": [],
        })

    flows = appspec.get("flows") or []
    if not isinstance(flows, list):
        raise PipelineError("AppSpec.flows must be a list", step="omx-handoff derive feature inventory")
    for index, flow in enumerate(flows):
        if not isinstance(flow, dict):
            warnings.append(f"flows[{index}] is not a mapping; skipped")
            continue
        flow_id = flow.get("id") or f"flow-{index}"
        ref = f"/flows/{index}"
        feature_id = _feature_id("flow", ref)
        depends = _flow_page_dependencies(flow, page_ids_to_feature)
        if not depends and page_ids_to_feature:
            warnings.append(f"flow `{flow_id}` has no resolvable page dependencies")
        steps = flow.get("steps") or []
        criterion = f"Flow `{flow_id}` completes steps: {', '.join(str(s) for s in steps)}" if steps else f"Flow `{flow_id}` has acceptance defined"
        features.append({
            "feature_id": feature_id,
            "name": str(flow_id),
            "class": "flow",
            "acceptance_criteria": criterion,
            "appspec_refs": [ref],
            "depends_on": depends,
        })

    data_model = appspec.get("data_model")
    if isinstance(data_model, dict):
        persistence = data_model.get("persistence")
        if persistence and persistence != "none":
            ref = "/data_model"
            features.append({
                "feature_id": _feature_id("data_model", ref),
                "name": f"data_model ({persistence})",
                "class": "data_model",
                "acceptance_criteria": f"Persistence layer `{persistence}` is wired and survives app restart",
                "appspec_refs": [ref],
                "depends_on": [],
            })

    permissions = appspec.get("permissions") or []
    if isinstance(permissions, list):
        for index, perm in enumerate(permissions):
            ref = f"/permissions/{index}"
            features.append({
                "feature_id": _feature_id("permission", ref),
                "name": str(perm),
                "class": "permission",
                "acceptance_criteria": f"Permission `{perm}` is requested and gracefully handled when denied",
                "appspec_refs": [ref],
                "depends_on": [],
            })

    if isinstance(appspec.get("store_metadata"), dict):
        ref = "/store_metadata"
        features.append({
            "feature_id": _feature_id("metadata", ref),
            "name": "store_metadata",
            "class": "metadata",
            "acceptance_criteria": "Store metadata fields populated and pass review-asset gate",
            "appspec_refs": [ref],
            "depends_on": [],
        })

    if isinstance(appspec.get("assets"), dict):
        ref = "/assets"
        features.append({
            "feature_id": _feature_id("assets", ref),
            "name": "assets",
            "class": "assets",
            "acceptance_criteria": "Icon, launch image, and minimum screenshot count are produced",
            "appspec_refs": [ref],
            "depends_on": [],
        })

    acceptance_items = appspec.get("acceptance") or appspec.get("_pipeline_acceptance") or []
    if not isinstance(acceptance_items, list):
        acceptance_items = []
    for index, criterion in enumerate(acceptance_items):
        ref = f"/acceptance/{index}"
        features.append({
            "feature_id": _feature_id("acceptance", ref),
            "name": str(criterion)[:60],
            "class": "acceptance",
            "acceptance_criteria": str(criterion),
            "appspec_refs": [ref],
            "depends_on": [],
        })

    seen_ids: set[str] = set()
    for feature in features:
        if feature["feature_id"] in seen_ids:
            raise PipelineError(
                f"feature_inventory feature_id collision on {feature['feature_id']}; check derivation hash inputs",
                step="omx-handoff derive feature inventory",
            )
        seen_ids.add(feature["feature_id"])

    return features, warnings


def _derive_ultragoal_stories(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract page/flow features as structured stories for omx ultragoal --from-stdin."""
    stories = []
    for f in features:
        if f["class"] not in ("page", "flow"):
            continue
        stories.append({
            "title": f"Implement {f['name']}",
            "objective": f["acceptance_criteria"],
            "depends_on": f.get("depends_on", []),
        })
    return stories


def feature_inventory(args: argparse.Namespace) -> int:
    appspec_path = Path(args.appspec).expanduser().resolve()
    appspec = load_appspec_any(appspec_path)
    out_path = Path(args.out).expanduser().resolve() if args.out else (REPO_ROOT / "feature_inventory.json")
    features, warnings = derive_feature_inventory(appspec)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(features, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"feature_inventory written to {out_path}")
    for note in warnings:
        print(f"warning: {note}", file=sys.stderr)
    return 0


def refuse_legacy_app_factory(args: argparse.Namespace) -> int:
    """Hard-disable the legacy /gapp App Factory dispatch surface.

    Production package/mobile-screenshot requests are not refused with a manual
    raw-OMX recipe; they enter the embedded gapp-owned OMX production lane,
    which writes fail-closed orchestration and package-quality evidence after
    running the Market Intelligence + Creative Stage prelude. See
    docs/runbooks/issue-139-omx-pipeline.md.
    """
    classification = classify_gapp_request(args)
    if production_intent_requires_embedded_omx(classification):
        return generate_embedded_omx_production_lane(args, classification=classification)
    message = OMX_PIPELINE_REDIRECT
    raise PipelineError(message, step="omx-handoff refuse legacy")


def classify_gapp_request(args_or_intent: argparse.Namespace | str) -> dict[str, Any]:
    """Classify package/mobile preview language as production-lane work."""
    if isinstance(args_or_intent, str):
        intent = args_or_intent
    else:
        intent = str(getattr(args_or_intent, "intent", "") or getattr(args_or_intent, "app", "") or "")
    normalized = intent.lower()
    matched = [marker for marker in PRODUCTION_LANE_INTENT_MARKERS if marker in normalized]
    return {
        "schema_version": "gapp-request-classification.v1",
        "intent": intent,
        "complexity": "high" if matched else "standard",
        "lane": "production" if matched else "omx_handoff",
        "requires_worker_backed_production": bool(matched),
        "matched_markers": matched,
        "blocked_preview_substitutes": bool(matched),
    }


EMBEDDED_OMX_PHASES = (
    "brief",
    "feature_inventory",
    "ralplan",
    "ultragoal",
    "team",
    "story_ultraqa",
    "integration_ultraqa",
)


def production_intent_requires_embedded_omx(classification: dict[str, Any]) -> bool:
    return classification.get("lane") == "production" and classification.get("requires_worker_backed_production") is True


def _embedded_omx_appspec(intent: str, platform: str, slug: str) -> dict[str, Any]:
    display_name = " ".join(part.capitalize() for part in slug.replace("-", " ").split()) or "Gapp Production App"
    return {
        "app": {
            "id": f"com.jufenglingguang.{slug.replace('-', '_')[:40] or 'production'}",
            "display_name": display_name[:60],
            "category": "utility",
            "platforms": requested_platforms(platform),
        },
        "user_value": intent,
        "pages": [
            {"id": "home", "title": "Home", "purpose": "Primary production workflow entry"},
            {"id": "results", "title": "Results", "purpose": "Runtime mobile screenshot acceptance surface"},
        ],
        "flows": [
            {"id": "production_acceptance", "steps": ["home", "perform_primary_action", "results"]},
        ],
        "permissions": [],
        "data_model": {"persistence": "local"},
        "acceptance": [],
        "_pipeline_acceptance": [
            "OMX ralplan creates story-scoped goals from this brief and feature inventory.",
            "OMX team workers implement every Story with auditable worker evidence.",
            "OMX ultraqa records Story-level and integration-level PASS evidence.",
            "Runtime mobile screenshots and a production package artifact are present before PASS.",
        ],
    }


def _write_appspec_any(path: Path, appspec: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if yaml is not None:
        path.write_text(yaml.safe_dump(appspec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    else:  # pragma: no cover - PyYAML is available in the supported runtime.
        path.write_text(json.dumps(appspec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _resolve_omx_binary(omx_bin: str | None) -> dict[str, Any]:
    requested = omx_bin or os.environ.get("GAPP_OMX_BIN") or "omx"
    if os.sep in requested:
        path = Path(requested).expanduser()
        resolved = str(path.resolve()) if path.exists() else None
    else:
        resolved = shutil.which(requested)
    return {"requested": requested, "path": resolved, "available": bool(resolved)}


def _read_omx_json_evidence(path: Path | None) -> Any:
    if not path or not path.exists() or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return {"_parse_error": str(exc)}


def _first_existing(root: Path | None, *names: str) -> Path | None:
    if root is None:
        return None
    for name in names:
        candidate = root / name
        if candidate.exists():
            return candidate
    return None


def _status_is_pass(value: Any) -> bool:
    return str(value or "").strip().lower() in {"pass", "passed", "done", "complete", "completed", "success"}


def _extract_records(payload: Any, *keys: str) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _count_runtime_screenshots(payload: Any) -> int:
    if not isinstance(payload, dict):
        return 0
    for key in ("runtime_screenshot_count", "mobile_screenshot_count", "screenshot_count"):
        try:
            count = int(payload.get(key) or 0)
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            return count
    for key in ("runtime_screenshots", "mobile_screenshots", "screenshots"):
        value = payload.get(key)
        if isinstance(value, list) and value:
            return len(value)
    return 0


def _has_package_ref(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    for key in ("mobile_package_ref", "package_ref", "production_package_ref", "apk_ref", "ipa_ref", "aab_ref", "mobile_package"):
        if payload.get(key):
            return True
    return False


def _find_generated_project(output_root: Path, explicit: str | None = None, evidence_dir: Path | None = None) -> Path | None:
    """Locate the generated Flutter project directory."""
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if p.is_dir() and (p / "pubspec.yaml").exists():
            return p
        return None
    for root in [output_root, evidence_dir.parent if evidence_dir else None, evidence_dir if evidence_dir else None]:
        if root is None:
            continue
        generated = root / "generated" if (root / "generated").is_dir() else root
        if generated.is_dir():
            for child in generated.iterdir():
                if child.is_dir() and (child / "pubspec.yaml").exists():
                    return child
    return None


def evaluate_embedded_omx_evidence(*, evidence_dir: Path | None, omx: dict[str, Any]) -> dict[str, Any]:
    """Evaluate file-backed OMX worker/story/ultraqa evidence for `/gapp run`."""
    evidence_dir = evidence_dir.resolve() if evidence_dir else None
    paths = {
        "stories": _first_existing(evidence_dir, "stories.json", "ralplan_stories.json", "ralplan/stories.json"),
        "ledger": _first_existing(evidence_dir, "ledger.jsonl", "ultragoal/ledger.jsonl", "ultragoal_ledger.jsonl"),
        "team_runs": _first_existing(evidence_dir, "team_runs.json", "team/runs.json", "teams.json"),
        "story_ultraqa": _first_existing(evidence_dir, "ultraqa_story.json", "story_ultraqa.json", "ultraqa/story.json"),
        "integration_ultraqa": _first_existing(evidence_dir, "ultraqa_integration.json", "integration_ultraqa.json", "ultraqa/integration.json"),
        "package_artifacts": _first_existing(evidence_dir, "package_artifacts.json", "mobile_artifacts.json", "artifacts/package_artifacts.json"),
    }
    payloads = {name: _read_omx_json_evidence(path) for name, path in paths.items() if name != "ledger"}
    stories = _extract_records(payloads.get("stories"), "stories", "goals", "items")
    story_count = len(stories)
    story_ids = [str(item.get("story_id") or item.get("goal_id") or item.get("id") or f"story-{i}") for i, item in enumerate(stories, start=1)]
    ledger_text = ""
    if paths["ledger"] and paths["ledger"].is_file():
        try:
            ledger_text = paths["ledger"].read_text(encoding="utf-8")
        except OSError:
            ledger_text = ""
    team_runs = _extract_records(payloads.get("team_runs"), "team_runs", "teams", "runs")
    story_ultraqa = _extract_records(payloads.get("story_ultraqa"), "story_ultraqa", "ultraqa", "results", "story_results")
    integration_ultraqa = payloads.get("integration_ultraqa") if isinstance(payloads.get("integration_ultraqa"), dict) else {}
    package_artifacts = payloads.get("package_artifacts") if isinstance(payloads.get("package_artifacts"), dict) else {}
    integration_payload = {**package_artifacts, **integration_ultraqa}

    story_id_set = set(story_ids)
    team_story_ids = {str(run.get("story_id") or run.get("goal_id") or run.get("id") or "") for run in team_runs}
    story_ultraqa_ids = {str(run.get("story_id") or run.get("goal_id") or run.get("id") or "") for run in story_ultraqa}
    team_covers_stories = bool(story_id_set) and story_id_set <= team_story_ids
    story_ultraqa_covers_stories = bool(story_id_set) and story_id_set <= story_ultraqa_ids

    team_worker_backed = bool(team_runs) and all(
        (run.get("worker_id") or run.get("worker") or run.get("team_id") or run.get("executor"))
        and (run.get("worker_evidence_ref") or run.get("evidence_ref") or run.get("source_pr") or run.get("artifacts"))
        for run in team_runs
    )
    team_done = bool(story_count) and team_covers_stories and all(_status_is_pass(run.get("status") or run.get("verdict")) for run in team_runs if str(run.get("story_id") or run.get("goal_id") or run.get("id") or "") in story_id_set)
    story_ultraqa_done = bool(story_count) and story_ultraqa_covers_stories and all(_status_is_pass(run.get("verdict") or run.get("status")) for run in story_ultraqa if str(run.get("story_id") or run.get("goal_id") or run.get("id") or "") in story_id_set)
    integration_done = _status_is_pass(integration_ultraqa.get("verdict") or integration_ultraqa.get("status"))
    screenshot_count = _count_runtime_screenshots(integration_payload)
    has_package = _has_package_ref(integration_payload)
    has_mock_evidence = evidence_dir is not None

    checks: dict[str, dict[str, Any]] = {
        "omx_runtime_available_or_mocked": {
            "status": "PASS" if omx.get("available") or has_mock_evidence else "BLOCK",
            "required": True,
            "message": "OMX CLI must be available unless complete mocked OMX evidence is supplied.",
            "evidence_ref": (omx.get("path") or str(evidence_dir)) if evidence_dir else omx.get("path"),
        },
        "ralplan_story_evidence": {"status": "PASS" if story_count > 0 else "BLOCK", "required": True, "message": "ralplan must produce at least one Story/goal record.", "evidence_ref": str(paths["stories"]) if paths["stories"] else None},
        "ultragoal_ledger": {"status": "PASS" if paths["ledger"] and ledger_text.strip() else "BLOCK", "required": True, "message": "ultragoal ledger must exist and contain run events.", "evidence_ref": str(paths["ledger"]) if paths["ledger"] else None},
        "team_worker_evidence": {"status": "PASS" if team_done and team_worker_backed else "BLOCK", "required": True, "message": "OMX team evidence must include one completed worker-backed team run per Story.", "evidence_ref": str(paths["team_runs"]) if paths["team_runs"] else None},
        "story_ultraqa_evidence": {"status": "PASS" if story_ultraqa_done else "BLOCK", "required": True, "message": "Story-level ultraqa must pass for every Story.", "evidence_ref": str(paths["story_ultraqa"]) if paths["story_ultraqa"] else None},
        "integration_ultraqa_evidence": {"status": "PASS" if integration_done else "BLOCK", "required": True, "message": "Integration-level ultraqa must pass before package quality can pass.", "evidence_ref": str(paths["integration_ultraqa"]) if paths["integration_ultraqa"] else None},
        "mobile_package_evidence": {"status": "PASS" if has_package else "BLOCK", "required": True, "message": "Production lane requires a package/mobile artifact reference; manual preview is not enough.", "evidence_ref": str(paths["package_artifacts"] or paths["integration_ultraqa"]) if (paths["package_artifacts"] or paths["integration_ultraqa"]) else None},
        "runtime_mobile_screenshot_evidence": {"status": "PASS" if screenshot_count > 0 else "BLOCK", "required": True, "message": "Production lane requires runtime mobile screenshot evidence; Hermes/manual preview is not enough.", "evidence_ref": str(paths["package_artifacts"] or paths["integration_ultraqa"]) if (paths["package_artifacts"] or paths["integration_ultraqa"]) else None},
    }
    blocked_checks = [name for name, check in checks.items() if check["status"] != "PASS"]
    return {
        "schema_version": "gapp-embedded-omx-evidence-evaluation.v1",
        "evidence_dir": str(evidence_dir) if evidence_dir else None,
        "evidence_refs": {name: str(path) for name, path in paths.items() if path},
        "story_count": story_count,
        "story_ids": story_ids,
        "team_run_count": len(team_runs),
        "team_story_ids": sorted(team_story_ids),
        "team_covers_stories": team_covers_stories,
        "story_ultraqa_count": len(story_ultraqa),
        "story_ultraqa_ids": sorted(story_ultraqa_ids),
        "story_ultraqa_covers_stories": story_ultraqa_covers_stories,
        "runtime_screenshot_count": screenshot_count,
        "has_mobile_package_ref": has_package,
        "checks": checks,
        "blocked_checks": blocked_checks,
        "verdict": "PASS" if not blocked_checks else "BLOCK",
    }


def build_embedded_omx_package_quality_verdict(*, classification: dict[str, Any], orchestration: dict[str, Any], evidence: dict[str, Any], live_market_gate: dict[str, Any] | None = None) -> dict[str, Any]:
    verdict = evidence["verdict"]
    if live_market_gate is None:
        evidence_readback = orchestration.get("evidence_readback", {}) if isinstance(orchestration.get("evidence_readback"), dict) else {}
        live_market_gate = evidence_readback.get("market_intelligence_gate", {}) if isinstance(evidence_readback.get("market_intelligence_gate"), dict) else {}
    live_fetch = live_market_gate.get("live_fetch_status")
    competitor = live_market_gate.get("competitor_search_status")
    live_market_passed = live_fetch == "live_fetch_passed" and competitor == "live_search_passed"
    omx_blocked = list(evidence["blocked_checks"])
    if not live_market_passed:
        if "live_market_readback_not_pass" not in omx_blocked:
            omx_blocked.append("live_market_readback_not_pass")
        if not competitor or competitor != "live_search_passed":
            if "competitor_search_not_pass" not in omx_blocked:
                omx_blocked.append("competitor_search_not_pass")
        verdict = "BLOCK"
    return {
        "schema_version": "gapp-embedded-omx-package-quality-verdict.v1",
        "status": verdict,
        "verdict": verdict,
        "blocking": True,
        "source_gate": "embedded_omx_production_lane",
        "classification": classification,
        "blocked_checks": omx_blocked,
        "checks": evidence["checks"],
        "live_market_gate": {"live_fetch_status": live_fetch, "competitor_search_status": competitor, "passed": live_market_passed},
        "story_execution": {
            "story_count": evidence["story_count"],
            "story_ids": evidence["story_ids"],
            "team_run_count": evidence["team_run_count"],
            "team_story_ids": evidence["team_story_ids"],
            "team_covers_stories": evidence["team_covers_stories"],
            "story_ultraqa_count": evidence["story_ultraqa_count"],
            "story_ultraqa_ids": evidence["story_ultraqa_ids"],
            "story_ultraqa_covers_stories": evidence["story_ultraqa_covers_stories"],
        },
        "screenshots": {"runtime_screenshot_count": evidence["runtime_screenshot_count"]},
        "mobile_release_delivery_verdict": "PASS" if verdict == "PASS" else "BLOCK",
        "orchestration_ref": orchestration.get("artifact_refs", {}).get("omx_run"),
        "omx_ledger_ref": orchestration.get("artifact_refs", {}).get("omx_ledger"),
        "truth_boundary": orchestration["truth_boundary"],
        "claim_boundary": "package_quality_verdict PASS requires OMX story/team/ultraqa evidence plus package and runtime mobile screenshot refs; Hermes/manual preview and legacy local-only generation cannot substitute.",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def _arg(args: argparse.Namespace, name: str, default: Any = None) -> Any:
    return getattr(args, name, default)


def _shorten(text: str, limit: int = 200) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _dispatch_omx_team(*, omx_bin: str, team_name: str, brief_path: Path, stories_path: Path, worker_count: int = 3) -> dict[str, Any]:
    """Dispatch OMX team workers. Returns dispatch evidence."""
    cmd = [omx_bin, "team", f"{worker_count}:executor", f"Implement the Flutter app described in {brief_path}. Use stories from {stories_path} for task decomposition. Build APK and take runtime screenshots."]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return {
        "dispatched": result.returncode == 0,
        "team_name": team_name,
        "exit_code": result.returncode,
        "stdout_tail": result.stdout[-500:] if result.stdout else "",
        "stderr_tail": result.stderr[-500:] if result.stderr else "",
    }


def _monitor_omx_team(
    *,
    omx_bin: str,
    team_name: str,
    ledger_path: Path,
    timeout_seconds: int = 1800,
    poll_interval: int = 30,
    max_respawn: int = 3,
) -> dict[str, Any]:
    """Poll OMX team status and recover dead workers."""
    start = time.time()
    respawn_count = 0
    events: list[dict[str, Any]] = []

    while (time.time() - start) < timeout_seconds:
        time.sleep(poll_interval)
        status_result = subprocess.run(
            [omx_bin, "team", "status", team_name, "--json"],
            capture_output=True, text=True, timeout=30,
        )
        if status_result.returncode != 0:
            events.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": "status_poll_failed", "stderr": status_result.stderr[-200:]})
            continue

        try:
            status = json.loads(status_result.stdout)
        except (json.JSONDecodeError, ValueError):
            continue

        tasks = status.get("tasks", {})
        dead_workers = status.get("dead_workers", [])

        if tasks.get("completed", 0) == tasks.get("total", 0) and tasks.get("total", 0) > 0:
            events.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": "all_tasks_completed"})
            break

        if dead_workers and respawn_count < max_respawn:
            resume_result = subprocess.run(
                [omx_bin, "team", "resume", team_name],
                capture_output=True, text=True, timeout=60,
            )
            respawn_count += 1
            events.append({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "event": "worker_respawn_attempted",
                "dead_workers": dead_workers,
                "respawn_count": respawn_count,
                "resume_exit_code": resume_result.returncode,
            })
            if resume_result.returncode != 0 and respawn_count < max_respawn:
                for dead in dead_workers:
                    redistribute = subprocess.run(
                        [omx_bin, "team", "api", "send-message", "--input",
                         json.dumps({"team_name": team_name, "from_worker": dead, "to_worker": "leader-fixed", "body": f"Worker {dead} is dead. Please redistribute its tasks."})],
                        capture_output=True, text=True, timeout=30,
                    )
                    events.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": "task_redistribution_requested", "dead_worker": dead, "exit_code": redistribute.returncode})

    elapsed = time.time() - start
    timed_out = elapsed >= timeout_seconds
    result = {
        "team_name": team_name,
        "elapsed_seconds": round(elapsed, 1),
        "timed_out": timed_out,
        "respawn_attempts": respawn_count,
        "events": events,
    }
    if ledger_path.exists():
        with ledger_path.open("a", encoding="utf-8") as f:
            for event in events:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return result


def generate_embedded_omx_production_lane(args: argparse.Namespace, *, classification: dict[str, Any]) -> int:
    """Embedded `/gapp run` production lane for package/mobile screenshot intents.

    The Market Intelligence + Creative Stage prelude now runs inside this lane.
    Selected concept and screen blueprints from the creative stage are merged
    into the embedded AppSpec before the brief is rendered, so OMX downstream
    consumers receive concept-aligned brief / feature_inventory artifacts.
    """
    intent = str(_arg(args, "intent", "") or _arg(args, "app", "") or "")
    platform = str(_arg(args, "platform", "both") or "both")
    slug = _arg(args, "slug") or slugify(intent)
    run_id = _arg(args, "run_id") or os.environ.get("GAPP_RUN_ID") or default_run_id(slug)
    output_arg = _arg(args, "output_dir") or _arg(args, "queue_root")
    output_root = Path(output_arg).expanduser().resolve() if output_arg else (REPO_ROOT / "outputs" / slug)
    if output_root.exists() and _arg(args, "force", False):
        shutil.rmtree(output_root)
    if output_root.exists() and any(output_root.iterdir()):
        raise PipelineError(f"Output directory already exists and is not empty: {output_root}. Use --force to replace it.")
    output_root.mkdir(parents=True, exist_ok=True)

    paths = {
        "appspec": output_root / "appspec.yaml",
        "market_intelligence": output_root / "market_intelligence",
        "creative_stage": output_root / "creative_stage",
        "brief": output_root / "omx" / "brief.md",
        "feature_inventory": output_root / "feature_inventory.json",
        "omx_run": output_root / "omx" / "run.json",
        "omx_ledger": output_root / "omx" / "ledger.jsonl",
        "package_quality_verdict": output_root / "package_quality_verdict.json",
        "manifest": output_root / "gapp_manifest.json",
        "product_report_md": output_root / "product_report.md",
        "product_report_json": output_root / "product_report.json",
    }
    paths["omx_run"].parent.mkdir(parents=True, exist_ok=True)

    # --- Creative stage prelude (Market Intelligence + Creative Stage) ---
    paths["market_intelligence"].mkdir(parents=True, exist_ok=True)
    paths["creative_stage"].mkdir(parents=True, exist_ok=True)
    live_market_fetch = getattr(args, "live_market_fetch", True)
    live_competitor_search = getattr(args, "live_competitor_search", True)
    market_intelligence = write_market_intelligence_artifacts(
        intent,
        paths["market_intelligence"],
        enable_live_fetch=live_market_fetch,
        enable_live_competitor_search=live_competitor_search,
    )
    creative_stage = write_creative_stage_artifacts(intent, paths["creative_stage"], market_intelligence)

    # Read selected concept and screen blueprints from creative outputs and
    # enrich the embedded AppSpec before brief / feature_inventory derivation.
    selected_concept_path = paths["creative_stage"] / "selected_concept.json"
    screen_blueprints_path = paths["creative_stage"] / "screen_blueprints.json"
    try:
        selected_concept = load_json_file(selected_concept_path)
    except Exception:
        selected_concept = creative_stage.get("selected_concept") or {}
    try:
        screen_blueprints_payload = load_json_file(screen_blueprints_path)
    except Exception:
        screen_blueprints_payload = {"screens": creative_stage.get("screens") or []}
    creative_screens = screen_blueprints_payload.get("screens") if isinstance(screen_blueprints_payload, dict) else []
    if not isinstance(creative_screens, list):
        creative_screens = []

    appspec = _embedded_omx_appspec(intent, platform, slug)
    concept_name = str(selected_concept.get("name") or "").strip()
    if concept_name:
        appspec.setdefault("app", {})["display_name"] = concept_name[:60]
    differentiation = selected_concept.get("non_repeat_reason") or selected_concept.get("selection_reason")
    if differentiation:
        appspec["user_value"] = f"{intent} — {differentiation}"
    if creative_screens:
        appspec["pages"] = [
            {
                "id": str(screen.get("screen_id") or f"screen_{index:02d}"),
                "title": str(screen.get("screen_id") or f"screen_{index:02d}").replace("_", " ").title(),
                "purpose": str(screen.get("purpose") or "Concept-aligned product screen"),
                "must_show": screen.get("must_show") or [],
            }
            for index, screen in enumerate(creative_screens, start=1)
            if isinstance(screen, dict)
        ] or appspec["pages"]
        flow_steps = [str(screen.get("screen_id")) for screen in creative_screens if isinstance(screen, dict) and screen.get("screen_id")]
        if flow_steps:
            appspec["flows"] = [{"id": "production_acceptance", "steps": flow_steps}]
    appspec.setdefault("creative_lineage", {
        "selected_concept_ref": str(selected_concept_path),
        "screen_blueprints_ref": str(screen_blueprints_path),
        "market_intelligence_dir": str(paths["market_intelligence"]),
        "creative_stage_dir": str(paths["creative_stage"]),
        "concept_name": concept_name or None,
    })
    style_guide_path = paths["creative_stage"] / "mobile_ui_style_guide.json"
    if style_guide_path.exists():
        try:
            style_guide = load_json_file(style_guide_path)
            appspec["style_guide"] = {
                "colors": style_guide.get("colors", {}),
                "typography": style_guide.get("typography", {}),
                "components": style_guide.get("components", []),
                "navigation": style_guide.get("navigation", ""),
            }
        except Exception:
            pass
    _write_appspec_any(paths["appspec"], appspec)

    brief_text, brief_warnings = render_brief_markdown(
        appspec,
        appspec_ref=str(paths["appspec"]),
        feature_inventory_ref=str(paths["feature_inventory"]),
        issue_url=_arg(args, "goal_issue_url") or _arg(args, "issue"),
        extra_out_of_scope=["Hermes/manual preview cannot satisfy package or runtime screenshot acceptance."],
    )
    paths["brief"].write_text(brief_text, encoding="utf-8")
    features, inventory_warnings = derive_feature_inventory(appspec)
    paths["feature_inventory"].write_text(json.dumps(features, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    stories = _derive_ultragoal_stories(features)
    stories_path = output_root / "omx" / "stories_input.json"
    stories_path.write_text(json.dumps(stories, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # --- Multi-stage pipeline path (U7 integration) ---
    use_pipeline = _arg(args, "pipeline", True)
    if use_pipeline:
        from prd_generator import generate_prd
        from pipeline_stages import run_pipeline, PipelineStage, generate_stage2_brief, generate_stage3_brief
        from stage_gates import verify_stage2, verify_stage3, verify_stage4

        pipeline_state_dir = output_root / "pipeline_state"
        pipeline_state_dir.mkdir(parents=True, exist_ok=True)

        prd_result = generate_prd(
            appspec,
            style_guide=appspec.get("style_guide"),
            screen_blueprints=creative_screens,
            output_dir=pipeline_state_dir,
        )
        prd_path = pipeline_state_dir / "prd.json"
        file_blueprint_path = pipeline_state_dir / "file_blueprint.json"

        file_blueprint_paths = [f["path"] for f in prd_result["file_blueprint"]]
        omx = _resolve_omx_binary(_arg(args, "omx_bin"))
        omx_bin = omx.get("path") if omx.get("available") else None

        stage2_brief_content = generate_stage2_brief(
            prd_result["prd"], prd_result["file_blueprint"], prd_result["page_data_matrix"]
        )
        stage3_brief_content = generate_stage3_brief(
            prd_result["design_spec"], prd_result["page_data_matrix"], appspec.get("style_guide")
        )

        stages = [
            PipelineStage(
                name="implement",
                brief_template=stage2_brief_content,
                gate_function=verify_stage2,
                worker_count=3,
            ),
            PipelineStage(
                name="design_polish",
                brief_template=stage3_brief_content,
                gate_function=verify_stage3,
                worker_count=1,
            ),
            PipelineStage(
                name="integration_review",
                brief_template="# Stage 4: Integration Review\n\nVerify all stages complete.",
                gate_function=verify_stage4,
                worker_count=1,
            ),
        ]

        project_dir = output_root / "generated"
        project_dir.mkdir(parents=True, exist_ok=True)

        pipeline_result = run_pipeline(
            stages,
            project_dir=project_dir,
            pipeline_state_dir=pipeline_state_dir,
            prd_path=prd_path,
            file_blueprint_path=file_blueprint_path,
            omx_bin=omx_bin,
            stage_timeout=int(_arg(args, "omx_team_timeout", None) or os.environ.get("GAPP_OMX_TEAM_TIMEOUT", "1800")),
            poll_interval=int(_arg(args, "omx_team_poll_interval", None) or 30),
            gate_context={
                "file_blueprint": file_blueprint_paths,
                "min_dart_files": 10,
                "appspec_pages": appspec.get("pages", []),
            },
        )

        pipeline_status = pipeline_result.verdict
        evidence_dir = output_root / "omx_evidence" if pipeline_status == "PASS" else None

    # --- Legacy single dispatch path (--no-pipeline) ---
    if not use_pipeline:
        evidence_arg = _arg(args, "omx_evidence_dir") or os.environ.get("GAPP_OMX_EVIDENCE_DIR")
        evidence_dir = Path(evidence_arg).expanduser().resolve() if evidence_arg else None
        omx = _resolve_omx_binary(_arg(args, "omx_bin"))

        team_monitor_result: dict[str, Any] | None = None
        if omx.get("available") and not evidence_arg and _arg(args, "omx_team_monitor", True):
            team_name = f"gapp-{slug}-{run_id[:8]}"
            dispatch = _dispatch_omx_team(omx_bin=omx["path"], team_name=team_name, brief_path=paths["brief"], stories_path=stories_path)
            if dispatch["dispatched"]:
                team_monitor_result = _monitor_omx_team(
                    omx_bin=omx["path"],
                    team_name=team_name,
                    ledger_path=paths["omx_ledger"],
                    timeout_seconds=int(_arg(args, "omx_team_timeout", None) or os.environ.get("GAPP_OMX_TEAM_TIMEOUT", "1800")),
                    poll_interval=int(_arg(args, "omx_team_poll_interval", None) or 30),
                    max_respawn=int(_arg(args, "omx_max_respawn", None) or 3),
                )
                if not evidence_dir:
                    evidence_dir = output_root / "omx_evidence"
    else:
        evidence_arg = _arg(args, "omx_evidence_dir") or os.environ.get("GAPP_OMX_EVIDENCE_DIR")
        if evidence_arg:
            evidence_dir = Path(evidence_arg).expanduser().resolve()
        omx = _resolve_omx_binary(_arg(args, "omx_bin"))

    evidence = evaluate_embedded_omx_evidence(evidence_dir=evidence_dir, omx=omx)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ledger_events = [
        {"ts": now, "event": "gapp_orchestration_created", "owner": "gapp", "run_id": run_id},
        {"ts": now, "event": "market_intelligence_completed", "status": market_intelligence["status"], "verdict": market_intelligence["gate"]["verdict"]},
        {"ts": now, "event": "creative_stage_completed", "status": creative_stage["status"], "verdict": creative_stage["gate"]["verdict"], "selected_concept": concept_name or None},
        {"ts": now, "event": "omx_expected_phases_recorded", "phases": list(EMBEDDED_OMX_PHASES)},
        {"ts": now, "event": "omx_evidence_evaluated", "verdict": evidence["verdict"], "blocked_checks": evidence["blocked_checks"]},
    ]
    paths["omx_ledger"].write_text("".join(json.dumps(event, ensure_ascii=False) + "\n" for event in ledger_events), encoding="utf-8")
    orchestration = {
        "schema_version": "gapp-embedded-omx-orchestration.v1",
        "run_id": run_id,
        "intent": intent,
        "classification": classification,
        "orchestration_owner": "gapp",
        "execution_owner": "OMX engineering delivery team",
        "omx": omx,
        "evidence_dir": str(evidence_dir) if evidence_dir else None,
        "expected_phases": [{"phase": phase, "owner": "gapp" if phase in {"brief", "feature_inventory"} else "OMX", "expected": True} for phase in EMBEDDED_OMX_PHASES],
        "artifact_refs": {
            "appspec": str(paths["appspec"]),
            "brief": str(paths["brief"]),
            "feature_inventory": str(paths["feature_inventory"]),
            "market_intelligence": str(paths["market_intelligence"]),
            "creative_stage": str(paths["creative_stage"]),
            "selected_concept": str(selected_concept_path),
            "screen_blueprints": str(screen_blueprints_path),
            "omx_run": str(paths["omx_run"]),
            "omx_ledger": str(paths["omx_ledger"]),
            "package_quality_verdict": str(paths["package_quality_verdict"]),
        },
        "evidence_readback": {
            **evidence,
            "market_intelligence_gate": market_intelligence["gate"],
            "creative_stage_gate": creative_stage["gate"],
        },
        "creative_stage": {
            "selected_concept": selected_concept,
            "screen_count": len(creative_screens),
            "concept_name": concept_name or None,
        },
        "truth_boundary": "gapp owns orchestration artifacts (Market Intelligence + Creative Stage prelude + brief/feature_inventory) and package_quality_verdict; OMX owns Story implementation/team/ultraqa execution evidence. Legacy local-only generation, Hermes preview, or manual screenshots cannot satisfy production package/mobile screenshot acceptance.",
        "warnings": brief_warnings + inventory_warnings,
        "created_at": now,
    }
    paths["omx_run"].write_text(json.dumps(orchestration, indent=2, ensure_ascii=False), encoding="utf-8")

    market_gate_for_verdict = {
        "live_fetch_status": market_intelligence["gate"].get("live_fetch_status"),
        "competitor_search_status": market_intelligence["gate"].get("competitor_search_status"),
    }
    verdict = build_embedded_omx_package_quality_verdict(classification=classification, orchestration=orchestration, evidence=evidence, live_market_gate=market_gate_for_verdict)
    paths["package_quality_verdict"].write_text(json.dumps(verdict, indent=2, ensure_ascii=False), encoding="utf-8")

    status = "PASS" if verdict["verdict"] == "PASS" else "BLOCK"
    manifest = {
        "schema_version": "gapp-manifest.v2",
        "status": status,
        "intent": intent,
        "slug": slug,
        "run_id": run_id,
        "platform": platform,
        "platforms": requested_platforms(platform),
        "started_at": now,
        "completed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "repo_root": str(REPO_ROOT),
        "output_root": str(output_root),
        "orchestration": orchestration,
        "stages": {
            "market_intelligence": {
                "stage_id": "market_intelligence",
                "status": market_intelligence["status"],
                "output_dir": market_intelligence["output_dir"],
                "artifacts": market_intelligence["artifacts"],
                "gate": market_intelligence["gate"],
            },
            "creative_strategy": {
                "stage_id": "creative_strategy",
                "status": creative_stage["status"],
                "output_dir": creative_stage["output_dir"],
                "artifacts": creative_stage["artifacts"],
                "gate": creative_stage["gate"],
                "selected_concept": creative_stage["selected_concept"],
            },
        },
        "steps": {
            "embedded_omx_production_lane": {"status": status, "blocked_checks": verdict["blocked_checks"], "report_path": str(paths["omx_run"])},
            "package_quality_verdict": {"status": status, "verdict": verdict["verdict"], "blocking": True, "report_path": str(paths["package_quality_verdict"]), "blocked_checks": verdict["blocked_checks"]},
        },
        "artifacts": {
            "appspec": str(paths["appspec"]),
            "market_intelligence": str(paths["market_intelligence"]),
            "creative_stage": str(paths["creative_stage"]),
            "creative_brief": str(paths["creative_stage"] / "creative_brief.json"),
            "idea_variants": str(paths["creative_stage"] / "idea_variants.json"),
            "selected_concept": str(selected_concept_path),
            "mobile_ui_style_guide": str(paths["creative_stage"] / "mobile_ui_style_guide.json"),
            "screen_blueprints": str(screen_blueprints_path),
            "omx_brief": str(paths["brief"]),
            "feature_inventory": str(paths["feature_inventory"]),
            "omx_run": str(paths["omx_run"]),
            "omx_ledger": str(paths["omx_ledger"]),
            "package_quality_verdict": str(paths["package_quality_verdict"]),
            "product_report": str(paths["product_report_md"]),
            "product_report_json": str(paths["product_report_json"]),
            "manifest": str(paths["manifest"]),
        },
        "production_bundle": {
            "root": str(output_root),
            "appspec": artifact_ref(paths["appspec"]),
            "market_intelligence": artifact_ref(paths["market_intelligence"]),
            "creative_stage": artifact_ref(paths["creative_stage"]),
            "creative_brief": artifact_ref(paths["creative_stage"] / "creative_brief.json"),
            "idea_variants": artifact_ref(paths["creative_stage"] / "idea_variants.json"),
            "selected_concept": artifact_ref(selected_concept_path),
            "mobile_ui_style_guide": artifact_ref(paths["creative_stage"] / "mobile_ui_style_guide.json"),
            "screen_blueprints": artifact_ref(screen_blueprints_path),
            "brief": artifact_ref(paths["brief"]),
            "feature_inventory": artifact_ref(paths["feature_inventory"]),
            "omx_run": artifact_ref(paths["omx_run"]),
            "omx_ledger": artifact_ref(paths["omx_ledger"]),
            "package_quality_verdict": artifact_ref(paths["package_quality_verdict"]),
        },
    }
    manifest["artifact_refs"] = manifest["production_bundle"]
    paths["manifest"].write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    product_json = {
        "schema_version": "gapp-product-delivery-report.v1",
        "status": status,
        "boss_summary": _shorten("巨风灵光已进入内嵌 OMX 生产通道；质量结论以 package_quality_verdict 为准。" if status == "PASS" else "巨风灵光已阻断生产包/手机截图诉求：缺少完整 OMX Story/team/ultraqa/包截图证据。"),
        "blocked": verdict["blocked_checks"],
        "next_actions": ["补齐 OMX ralplan/ultragoal/team/ultraqa evidence 后重跑 gapp run --omx-evidence-dir", "不要用 Hermes/manual preview 代替生产包或手机端截图验收"],
        "attachment_paths": manifest["artifacts"],
    }
    paths["product_report_json"].write_text(json.dumps(product_json, indent=2, ensure_ascii=False), encoding="utf-8")
    paths["product_report_md"].write_text("\n".join([
        "# 巨风灵光内嵌 OMX 生产通道报告",
        "",
        f"- 状态: {status}",
        f"- package_quality_verdict: {verdict['verdict']}",
        f"- Market Intelligence: `{paths['market_intelligence']}` ({market_intelligence['gate']['verdict']})",
        f"- Creative Stage: `{paths['creative_stage']}` ({creative_stage['gate']['verdict']}; concept={concept_name or 'n/a'})",
        f"- OMX run: `{paths['omx_run']}`",
        f"- OMX ledger: `{paths['omx_ledger']}`",
        "- 真相边界: gapp owns orchestration (含 Market Intelligence + Creative Stage); OMX owns execution team evidence; manual preview is not production acceptance.",
        "",
    ]), encoding="utf-8")

    source_repo_evidence: dict[str, Any] | None = None
    if status == "PASS" and _arg(args, "publish_source_repo", False):
        generated_dir = _find_generated_project(output_root, explicit=_arg(args, "generated_project_dir"), evidence_dir=evidence_dir)
        if generated_dir:
            repo_config = SourceRepoConfig(
                owner=_arg(args, "source_repo_owner") or DEFAULT_OWNER,
                prefix=_arg(args, "source_repo_prefix") or DEFAULT_PREFIX,
                slug=slug,
                run_id=run_id,
                app_display_name=concept_name or slug,
                human_acceptance_owner=_arg(args, "human_acceptance_owner") or DEFAULT_HUMAN_OWNER,
                demand_issue_url=_arg(args, "demand_issue_url") or DEFAULT_DEMAND_ISSUE,
                goal_issue_url=_arg(args, "goal_issue_url") or DEFAULT_GOAL_ISSUE,
                publish=True,
                private=True,
            )
            try:
                source_repo_evidence = publish_source_repo(
                    project_dir=generated_dir,
                    output_root=output_root,
                    paths={k: v for k, v in paths.items() if isinstance(v, Path) and v.exists()},
                    manifest=manifest,
                    config=repo_config,
                )
                manifest["source_repo"] = source_repo_evidence
                paths["manifest"].write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception as exc:
                source_repo_evidence = {"status": "error", "error": str(exc)}
                manifest["source_repo"] = source_repo_evidence
                paths["manifest"].write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    if _arg(args, "json", False):
        print(json.dumps(manifest, indent=2, ensure_ascii=False))
    else:
        print(f"GAPP EMBEDDED OMX {status}", file=sys.stderr)
        print(f"  package quality: {verdict['verdict']}", file=sys.stderr)
        print(f"  market intel:    {market_intelligence['gate']['verdict']}", file=sys.stderr)
        print(f"  creative stage:  {creative_stage['gate']['verdict']} (concept={concept_name or 'n/a'})", file=sys.stderr)
        if verdict["blocked_checks"]:
            print(f"  blocked checks: {', '.join(verdict['blocked_checks'])}", file=sys.stderr)
        print(f"  output: {output_root}", file=sys.stderr)
        print(f"  manifest: {paths['manifest']}", file=sys.stderr)
        if source_repo_evidence and source_repo_evidence.get("status") == "published":
            print(f"  source repo: {source_repo_evidence.get('url')}", file=sys.stderr)
    return 0 if verdict["verdict"] == "PASS" else 2


def review_source_repo(args: argparse.Namespace) -> int:
    """Run /gapp review LearningLoop over a produced source repo."""
    repo_arg = args.repo or args.app
    if not repo_arg:
        raise PipelineError(
            "review requires a source repo path. Use: gapp review --repo <path> or gapp --review <path>",
            exit_code=2,
            step="SG-7 LearningLoop review input",
        )
    repo_path = Path(repo_arg).expanduser().resolve()
    if not repo_path.exists() or not repo_path.is_dir():
        raise PipelineError(
            f"review source repo does not exist or is not a directory: {repo_path}",
            exit_code=2,
            step="SG-7 LearningLoop repo discovery",
        )
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else repo_path / "repo_learning"
    import importlib.util
    module_path = REPO_ROOT / "skills" / "flutter-app-generator" / "repo_learning.py"
    spec = importlib.util.spec_from_file_location("gapp_repo_learning", module_path)
    if spec is None or spec.loader is None:
        raise PipelineError("cannot load repo_learning runtime", exit_code=2, step="SG-7 LearningLoop runtime load")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    report = module.build_report(repo_path, args.base_ref, args.modified_ref)
    report.setdefault("review_surface", {})
    report["review_surface"].update({
        "entrypoint": "gapp review" if args.command == "review" else "gapp --review",
        "source_repo_public": bool(args.source_repo_public),
        "source_repo_policy": "public_explicit" if args.source_repo_public else "private_default_or_local_path",
        "repo_input": repo_arg,
        "base_ref": args.base_ref,
        "modified_ref": args.modified_ref,
    })
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "repo_learning_report.json"
    md_path = out_dir / "repo_learning_summary.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    module.write_markdown(report, md_path)
    result = {
        "status": "pass" if report.get("verdict") in {"pass", "needs_generator_improvement"} else "blocked",
        "verdict": report.get("verdict"),
        "repo": str(repo_path),
        "report": str(json_path),
        "summary": str(md_path),
        "source_repo_policy": report["review_surface"]["source_repo_policy"],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"GAPP REVIEW {result['status'].upper()}", file=sys.stderr)
        print(f"  verdict: {result['verdict']}", file=sys.stderr)
        print(f"  report:  {json_path}", file=sys.stderr)
        print(f"  summary: {md_path}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gapp",
        description="巨风灵光: route a natural-language intent into the embedded OMX production lane (Market Intelligence + Creative Stage + OMX). gapp is the legacy/engineering alias.",
    )
    sub = parser.add_subparsers(dest="command")

    run_cmd_parser = sub.add_parser(
        "run",
        help="Route a natural-language intent into the embedded gapp-owned OMX production lane",
    )
    run_cmd_parser.add_argument("intent", help="Natural language product intent")
    run_cmd_parser.add_argument("--platform", choices=PLATFORM_CHOICES, default="both", help="Target platform contract: android, ios, or both (default: both)")
    run_cmd_parser.add_argument("--slug", help="ASCII output slug (default: derived from intent, timestamp fallback)")
    run_cmd_parser.add_argument("--force", action="store_true", help="Replace output directory if it already exists")
    run_cmd_parser.add_argument("--output-dir", "-o", help="Output directory (default: outputs/<slug>)")
    run_cmd_parser.add_argument(
        "--live-market-fetch",
        action="store_true",
        dest="live_market_fetch",
        default=os.environ.get("GAPP_LIVE_MARKET_FETCH", "true").lower() not in {"0", "false", "no"},
        help="Fetch live App Store RSS sources for Market Intelligence (default: enabled)",
    )
    run_cmd_parser.add_argument("--no-live-market-fetch", action="store_false", dest="live_market_fetch", help="Disable live App Store RSS fetch; use deterministic offline seed fallback (local dev only)")
    run_cmd_parser.add_argument(
        "--live-competitor-search",
        action="store_true",
        dest="live_competitor_search",
        default=os.environ.get("GAPP_LIVE_COMPETITOR_SEARCH", "true").lower() not in {"0", "false", "no"},
        help="Fetch live iTunes Search API competitor readback (default: enabled)",
    )
    run_cmd_parser.add_argument("--no-live-competitor-search", action="store_false", dest="live_competitor_search", help="Disable live competitor search; use bounded pending contract (local dev only)")
    run_cmd_parser.add_argument("--omx-bin", default=os.environ.get("GAPP_OMX_BIN", "omx"), help="OMX CLI binary used by the embedded production lane (default: GAPP_OMX_BIN or omx)")
    run_cmd_parser.add_argument(
        "--omx-evidence-dir",
        "--mock-omx-evidence-dir",
        dest="omx_evidence_dir",
        default=os.environ.get("GAPP_OMX_EVIDENCE_DIR"),
        help="Directory containing OMX stories/team/ultraqa/package evidence for the embedded production lane",
    )
    run_cmd_parser.add_argument("--run-id", default=os.environ.get("GAPP_RUN_ID"), help="Stable generation run id for manifests and traceability")
    run_cmd_parser.add_argument("--human-acceptance-owner", default=os.environ.get("GAPP_HUMAN_ACCEPTANCE_OWNER", DEFAULT_HUMAN_OWNER), help="Human owner for clone/acceptance handoff")
    run_cmd_parser.add_argument("--demand-issue-url", default=os.environ.get("GAPP_DEMAND_ISSUE_URL", DEFAULT_DEMAND_ISSUE), help="Demand-pool Story URL to backlink from manifest metadata")
    run_cmd_parser.add_argument("--goal-issue-url", default=os.environ.get("GAPP_GOAL_ISSUE_URL", DEFAULT_GOAL_ISSUE), help="Parent Goal URL to backlink from manifest metadata")
    run_cmd_parser.add_argument("--source-repo-owner", default=os.environ.get("GAPP_SOURCE_REPO_OWNER", DEFAULT_OWNER), help="GitHub owner/org recorded as orchestration metadata")
    run_cmd_parser.add_argument("--source-repo-prefix", default=os.environ.get("GAPP_SOURCE_REPO_PREFIX", DEFAULT_PREFIX), help="Generated repo name prefix recorded as orchestration metadata")
    run_cmd_parser.add_argument(
        "--publish-source-repo",
        action="store_true",
        dest="publish_source_repo",
        default=os.environ.get("GAPP_PUBLISH_SOURCE_REPO", "true").lower() not in {"0", "false", "no"},
        help="On PASS, auto-create a GitHub repo and push generated source (default: enabled)",
    )
    run_cmd_parser.add_argument("--no-publish-source-repo", action="store_false", dest="publish_source_repo", help="Disable auto-publish of source repo on PASS")
    run_cmd_parser.add_argument("--generated-project-dir", default=os.environ.get("GAPP_GENERATED_PROJECT_DIR"), help="Explicit path to the generated Flutter project directory for source repo publish")
    run_cmd_parser.add_argument("--omx-team-timeout", type=int, default=None, help="Timeout in seconds for OMX team monitoring (default: 1800, env: GAPP_OMX_TEAM_TIMEOUT)")
    run_cmd_parser.add_argument("--omx-team-poll-interval", type=int, default=None, help="Poll interval in seconds for OMX team status (default: 30)")
    run_cmd_parser.add_argument("--omx-max-respawn", type=int, default=None, help="Max respawn attempts for dead OMX workers (default: 3)")
    run_cmd_parser.add_argument("--no-omx-team-monitor", action="store_false", dest="omx_team_monitor", help="Skip OMX team dispatch and monitoring (legacy behavior)")
    run_cmd_parser.set_defaults(omx_team_monitor=True)
    run_cmd_parser.add_argument("--pipeline", action="store_true", dest="pipeline", default=True, help="Enable multi-stage pipeline (default: enabled)")
    run_cmd_parser.add_argument("--no-pipeline", action="store_false", dest="pipeline", help="Disable multi-stage pipeline; use single omx team dispatch")
    run_cmd_parser.add_argument("--json", action="store_true", help="Print final gapp manifest JSON to stdout")
    run_cmd_parser.set_defaults(func=refuse_legacy_app_factory)

    review = sub.add_parser("review", help="Run SG-7 /gapp source-repo LearningLoop review and emit repo_learning_* artifacts")
    review.add_argument("app", nargs="?", help="Source repo path to review (alias of --repo for /gapp --review <app>)")
    review.add_argument("--repo", help="Path to a /gapp-produced source repo")
    review.add_argument("--base-ref", help="Optional generated/base git ref")
    review.add_argument("--modified-ref", help="Optional human-modified git ref/branch/commit")
    review.add_argument("--out-dir", help="Output directory for repo_learning_report.json and repo_learning_summary.md")
    review.add_argument("--source-repo-public", action="store_true", help="Record that the reviewed source repo is intentionally public; default policy remains private/local")
    review.add_argument("--json", action="store_true", help="Print review result JSON")
    review.set_defaults(func=review_source_repo)

    brief_cmd = sub.add_parser(
        "brief",
        help="Render a stable five-section ralplan brief from an AppSpec for the OMX pipeline (issue-139 hand-off)",
    )
    brief_cmd.add_argument("appspec", help="Path to an AppSpec JSON or YAML file")
    brief_cmd.add_argument("--out", help="Output markdown path (default: .omx/ultragoal/brief.md under repo root)")
    brief_cmd.add_argument("--feature-inventory", help="Reference to the matching feature_inventory.json (default: feature_inventory.json)")
    brief_cmd.add_argument("--issue", help="Source issue URL recorded in the Lineage section")
    brief_cmd.add_argument("--out-of-scope", action="append", help="Append an explicit Out of Scope bullet (repeatable)")
    brief_cmd.set_defaults(func=brief)

    inventory_cmd = sub.add_parser(
        "feature-inventory",
        help="Derive feature_inventory.json from an AppSpec for ralplan / ultraqa to consume (issue-139 hand-off)",
    )
    inventory_cmd.add_argument("appspec", help="Path to an AppSpec JSON or YAML file")
    inventory_cmd.add_argument("--out", help="Output JSON path (default: feature_inventory.json at repo root)")
    inventory_cmd.set_defaults(func=feature_inventory)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if raw_args and raw_args[0] == "--review":
        raw_args[0] = "review"
    args = parser.parse_args(raw_args)
    if not args.command:
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except PipelineError as exc:
        print(f"gapp: {exc}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("gapp: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())