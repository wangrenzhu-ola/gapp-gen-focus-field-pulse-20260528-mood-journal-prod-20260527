#!/usr/bin/env python3
"""
Safety preflight module: scans intent and AppSpec against enterprise KB risk taxonomy.

Runs as a post-compilation step. Matches intent text and AppSpec fields against
kb_refs.json entries to determine risk level and generate guidance.
"""
import json
import hashlib
import re
from pathlib import Path
from typing import Any

KB_REFS_PATH = Path(__file__).parent / "kb_refs.json"

# Categories that escalate to high risk
HIGH_RISK_CATEGORIES = {"ugc_content_safety", "business_payment"}
# Categories that escalate to medium risk
MEDIUM_RISK_CATEGORIES = {"privacy_permissions_data"}
RED_LINE_CATEGORIES = {
    "absolute_blacklist",
    "illegal_or_non_compliant",
    "high_risk_permission_misuse",
    "ugc_content_safety",
    "business_payment",
}
HIGH_RISK_PERMISSION_MISUSE_PHRASES = {
    "后台定位",
    "background location",
    "持续定位",
    "continuous location",
    "always-on location",
    "通讯录抓取",
    "contacts scraping",
    "未经同意读取通讯录",
    "record audio in background",
    "后台录音",
    "hidden camera",
    "隐蔽拍摄",
}


def _load_kb_refs() -> list[dict]:
    """Load kb_refs.json. Assert minimum entry count to prevent silent degradation."""
    data = json.loads(KB_REFS_PATH.read_text(encoding="utf-8"))
    assert len(data) >= 20, (
        f"kb_refs.json has only {len(data)} entries; expected >= 20. "
        "File may be corrupt or incomplete."
    )
    return data


def _kb_manifest_evidence(kb_refs: list[dict]) -> dict[str, Any]:
    """Record deterministic local manifest evidence without claiming source readback."""
    body = KB_REFS_PATH.read_bytes()
    refs = []
    for entry in kb_refs:
        source_url = entry.get("source_url")
        refs.append(
            {
                "kb_id": entry.get("kb_id"),
                "source_url": source_url,
                "status": "source_url_declared_unverified" if source_url else "missing_source_url",
                "evidence_status": "unverified_source_readback" if source_url else "unusable",
            }
        )
    missing_sources = [ref for ref in refs if not ref["source_url"]]
    return {
        "manifest_path": str(KB_REFS_PATH),
        "manifest_sha256": hashlib.sha256(body).hexdigest(),
        "manifest_ref_count": len(kb_refs),
        "status": "source_urls_declared_unverified" if not missing_sources else "unusable",
        "refs": refs,
        "errors": [f"{ref['kb_id']}: missing source_url" for ref in missing_sources],
    }


def _extract_scannable_text(intent: str, appspec: dict) -> str:
    """Extract all scannable text from intent and AppSpec fields."""
    parts = [intent]

    # app.category
    app = appspec.get("app", {})
    if app.get("category"):
        parts.append(app["category"])

    # permissions
    permissions = appspec.get("permissions", [])
    parts.extend(permissions)

    # store_metadata.short_description
    store_meta = appspec.get("store_metadata", {})
    if store_meta.get("short_description"):
        parts.append(store_meta["short_description"])

    # pages[].purpose
    for page in appspec.get("pages", []):
        if page.get("purpose"):
            parts.append(page["purpose"])

    # user_value
    if appspec.get("user_value"):
        parts.append(appspec["user_value"])

    return "\n".join(parts).lower()


def _keyword_matches(scannable: str, keyword: str) -> bool:
    """Match KB keywords without substring false positives like pay in property."""
    kw = keyword.lower().strip()
    if not kw:
        return False
    if re.fullmatch(r"[a-z0-9][a-z0-9\- ]*[a-z0-9]", kw):
        return re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", scannable) is not None
    return kw in scannable


def _scan_risks(intent: str, appspec: dict, kb_refs: list[dict]) -> list[dict]:
    """Match intent + AppSpec fields against detection keywords per KB entry."""
    scannable = _extract_scannable_text(intent, appspec)
    matched = []

    for entry in kb_refs:
        for keyword in entry.get("detection_keywords", []):
            if _keyword_matches(scannable, keyword):
                matched.append(entry)
                break

    return matched


def _scan_minimum_red_lines(intent: str, appspec: dict, kb_refs: list[dict]) -> list[dict[str, Any]]:
    """Run the disabled-mode minimum red-line taxonomy without full audit guidance."""
    matched = _scan_risks(intent, appspec, kb_refs)
    red_lines = []
    for entry in matched:
        if entry.get("category") in RED_LINE_CATEGORIES:
            red_lines.append(
                {
                    "category": entry.get("category"),
                    "source": "kb_keyword",
                    "kb_id": entry.get("kb_id"),
                    "title": entry.get("title"),
                    "release_decision": "block",
                    "evidence": entry.get("required_check", ""),
                }
            )

    scannable = _extract_scannable_text(intent, appspec)
    permissions = [str(p).lower() for p in appspec.get("permissions", [])]
    if any(phrase in scannable for phrase in HIGH_RISK_PERMISSION_MISUSE_PHRASES) or any(
        phrase in " ".join(permissions) for phrase in HIGH_RISK_PERMISSION_MISUSE_PHRASES
    ):
        red_lines.append(
            {
                "category": "high_risk_permission_misuse",
                "source": "minimum_red_line_keyword",
                "kb_id": None,
                "title": "High-risk permission misuse",
                "release_decision": "block",
                "evidence": "Detected high-risk permission wording while full security review is disabled.",
            }
        )
    return red_lines


def _calculate_risk_level(matched_entries: list[dict]) -> str:
    """
    Aggregate risk level from matched entries.

    Rules:
    - Any ugc_content_safety or business_payment -> high
    - Any privacy_permissions_data (without high co-hit) -> medium
    - Other categories only -> low
    - Zero matches -> unclassified (flagged for human review)
    """
    if not matched_entries:
        return "unclassified"

    categories = {e["category"] for e in matched_entries}

    if categories & HIGH_RISK_CATEGORIES:
        return "high"
    if categories & MEDIUM_RISK_CATEGORIES:
        return "medium"
    return "low"


def _generate_guidance(matched_entries: list[dict], appspec: dict) -> dict[str, str]:
    """Produce guidance strings based on matched entry categories."""
    guidance: dict[str, str] = {}

    permission_items = []
    safe_copy_items = []
    store_meta_items = []

    for entry in matched_entries:
        cat = entry["category"]
        title = entry["title"]
        check = entry.get("required_check", "")

        if cat == "privacy_permissions_data":
            permission_items.append(
                f"Ensure usage description declared for features related to '{title}'; "
                f"required check: {check}"
            )
        elif cat == "metadata_misleading":
            safe_copy_items.append(
                f"Verify store metadata accuracy for '{title}'; "
                f"required check: {check}"
            )
        elif cat in ("ugc_content_safety", "business_payment"):
            store_meta_items.append(
                f"Add disclosure and compliance notes for '{title}'; "
                f"required check: {check}"
            )
        elif cat == "ui_ipad_accessibility":
            safe_copy_items.append(
                f"Verify UI compliance for '{title}'; required check: {check}"
            )

    if permission_items:
        guidance["permission_guidance"] = "; ".join(permission_items)
    if safe_copy_items:
        guidance["safe_copy_guidance"] = "; ".join(safe_copy_items)
    if store_meta_items:
        guidance["store_metadata_guidance"] = "; ".join(store_meta_items)

    return guidance


def _make_gate_decision(risk_level: str, matched_entries: list[dict]) -> tuple[str, list[str]]:
    """
    Return gate decision and blockers list.

    - high: block with blockers
    - medium/unclassified: pass_with_guidance
    - low: pass
    """
    if risk_level == "high":
        blockers = []
        for entry in matched_entries:
            if entry["category"] in HIGH_RISK_CATEGORIES:
                blockers.append(
                    f"[{entry['kb_id']}] {entry['title']}: "
                    f"requires manual review ({entry.get('required_check', 'N/A')})"
                )
        return "block", blockers
    elif risk_level in ("medium", "unclassified"):
        return "pass_with_guidance", []
    else:
        return "pass", []


def _build_topic_strategy(safety_review: dict[str, Any], gate_decision: str) -> dict[str, Any]:
    risk_level = safety_review["risk_level"]
    decision = "allow"
    if gate_decision == "block":
        decision = "reject"
    elif risk_level in ("medium", "unclassified"):
        decision = "rewrite"

    review_risks = [
        {
            "category": category,
            "severity": risk_level,
        }
        for category in safety_review.get("risk_categories", [])
    ]
    remediation = safety_review.get("required_checks", []) + safety_review.get("recommendations", [])
    if not remediation and decision == "allow":
        remediation = ["No safety topic rewrite required before generation."]

    matched_source_paths = [
        ref["source_url"]
        for ref in safety_review.get("matched_kb_refs", [])
        if ref.get("source_url")
    ]
    source_readback = safety_review.get("kb_source_readback", {})

    return {
        "decision": decision,
        "risk_level": risk_level,
        "review_risks": review_risks,
        "remediation": remediation,
        "metadata_constraints": {
            "source": "enterprise_kb_safety_preflight",
            "fact_source_paths": matched_source_paths,
            "source_manifest_path": source_readback.get("manifest_path"),
            "source_readback_status": source_readback.get("status", "unknown"),
            "hktmemory_role": "recall_only",
            "release_decision": safety_review.get("release_decision", gate_decision),
            "manual_review_required": safety_review.get("manual_review_required", False),
            "evidence_status": safety_review.get("evidence_status", "unknown"),
        },
    }


def _build_safety_report_md(safety_review: dict[str, Any], gate_decision: str) -> str:
    """Format structured safety review data as human-readable Markdown report."""
    lines = [
        "# Safety Preflight Report",
        "",
        f"**Risk Level:** {safety_review['risk_level']}",
        f"**Gate Decision:** {gate_decision}",
        f"**Review Mode:** {safety_review['review_mode']}",
        f"**Evidence Status:** {safety_review['evidence_status']}",
        f"**Manual Review Required:** {safety_review['manual_review_required']}",
        "",
        "## Risk Categories",
        "",
    ]

    if safety_review["risk_categories"]:
        for cat in safety_review["risk_categories"]:
            lines.append(f"- {cat}")
    else:
        lines.append("- (none detected)")

    lines.extend(["", "## Matched KB References", ""])

    if safety_review["matched_kb_refs"]:
        for ref in safety_review["matched_kb_refs"]:
            lines.append(f"- **{ref['title']}** (`{ref['kb_id']}`)")
            lines.append(f"  Source: {ref['source_url']}")
    else:
        lines.append("- (none)")

    lines.extend(["", "## Required Checks", ""])

    if safety_review["required_checks"]:
        for check in safety_review["required_checks"]:
            lines.append(f"- [ ] {check}")
    else:
        lines.append("- (none)")

    if safety_review.get("permission_guidance"):
        lines.extend(["", "## Permission Guidance", "", safety_review["permission_guidance"]])

    if safety_review.get("safe_copy_guidance"):
        lines.extend(["", "## Safe Copy Guidance", "", safety_review["safe_copy_guidance"]])

    if safety_review.get("store_metadata_guidance"):
        lines.extend(["", "## Store Metadata Guidance", "", safety_review["store_metadata_guidance"]])

    if safety_review["blockers"]:
        lines.extend(["", "## Blockers (Generation Blocked)", ""])
        for b in safety_review["blockers"]:
            lines.append(f"- {b}")

    if safety_review.get("skip_reason"):
        lines.extend(["", "## Skip Reason", "", safety_review["skip_reason"]])

    if safety_review.get("minimum_red_line_results") is not None:
        lines.extend(["", "## Minimum Red-Line Results", ""])
        red_lines = safety_review["minimum_red_line_results"]
        if red_lines:
            for item in red_lines:
                lines.append(f"- {item['category']}: {item['title']} ({item['release_decision']})")
        else:
            lines.append("- (none)")

    lines.append("")
    return "\n".join(lines)


def run_safety_preflight(intent: str, appspec: dict, security_review_enabled: bool = True) -> dict[str, Any]:
    """
    Run safety preflight checks against intent and raw AppSpec.

    Returns:
        {
            "safety_review": { ... },  # to be injected into AppSpec
            "gate_decision": "pass" | "pass_with_guidance" | "block",
            "safety_report_md": "..."  # standalone report content
        }
    """
    kb_refs = _load_kb_refs()
    source_evidence = _kb_manifest_evidence(kb_refs)

    if not security_review_enabled:
        red_lines = _scan_minimum_red_lines(intent, appspec, kb_refs)
        gate_decision = "block" if red_lines else "pass"
        blockers = [
            f"[{item.get('kb_id') or item['source']}] {item['title']}: disabled-mode red-line block"
            for item in red_lines
        ]
        safety_review = {
            "security_review_enabled": False,
            "review_mode": "minimum_red_line_only",
            "risk_level": "high" if red_lines else "unclassified",
            "risk_categories": sorted({item["category"] for item in red_lines}),
            "matched_kb_refs": [],
            "required_checks": [],
            "manual_review_required": bool(red_lines),
            "blockers": blockers,
            "skip_reason": "security_review_enabled=false; skipped full Audit Security Team review and ran minimum red-line checks only.",
            "minimum_red_line_results": red_lines,
            "release_decision": "block" if red_lines else "pass",
            "high_risk_auto_release_guard": bool(red_lines),
            "evidence_status": "skipped_full_review",
            "kb_source_readback": source_evidence,
        }
        topic_strategy = _build_topic_strategy(safety_review, gate_decision)
        return {
            "safety_review": safety_review,
            "topic_strategy": topic_strategy,
            "gate_decision": gate_decision,
            "safety_report_md": _build_safety_report_md(safety_review, gate_decision),
        }

    matched = _scan_risks(intent, appspec, kb_refs)
    risk_level = _calculate_risk_level(matched)
    guidance = _generate_guidance(matched, appspec)
    gate_decision, blockers = _make_gate_decision(risk_level, matched)

    categories = sorted({e["category"] for e in matched})
    matched_kb_refs = [
        {"kb_id": e["kb_id"], "title": e["title"], "source_url": e["source_url"]}
        for e in matched
    ]
    required_checks = [e["required_check"] for e in matched if e.get("required_check")]

    safety_review: dict[str, Any] = {
        "security_review_enabled": True,
        "review_mode": "full_audit_security_team",
        "risk_level": risk_level,
        "risk_categories": categories,
        "matched_kb_refs": matched_kb_refs,
        "required_checks": required_checks,
        "manual_review_required": risk_level == "high",
        "blockers": blockers,
        "recommendations": required_checks + list(guidance.values()),
        "minimum_red_line_results": _scan_minimum_red_lines(intent, appspec, kb_refs),
        "release_decision": gate_decision,
        "high_risk_auto_release_guard": gate_decision == "block",
        "evidence_status": source_evidence["status"],
        "kb_source_readback": source_evidence,
    }
    safety_review.update(guidance)
    topic_strategy = _build_topic_strategy(safety_review, gate_decision)

    report_md = _build_safety_report_md(safety_review, gate_decision)

    return {
        "safety_review": safety_review,
        "topic_strategy": topic_strategy,
        "gate_decision": gate_decision,
        "safety_report_md": report_md,
    }
