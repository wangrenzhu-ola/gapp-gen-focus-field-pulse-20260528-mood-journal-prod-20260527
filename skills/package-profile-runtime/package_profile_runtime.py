#!/usr/bin/env python3
"""PackageProfile runtime bridge for sanitized A-package inputs.

This module accepts a local JSON PackageProfile sample and emits:
- an AppSpec-compatible JSON document,
- a PackagePipeline evidence JSON document,
- a typed blocker/redaction report for sensitive or unsupported fields.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any


APP_CATEGORIES = {
    "productivity",
    "utility",
    "lifestyle",
    "health_fitness",
    "entertainment",
    "education",
    "finance",
    "social",
    "travel",
    "food_drink",
}
TEMPLATES = {
    "single_tool_utility",
    "list_detail",
    "timer_tracker",
    "quiz_game",
    "media_viewer",
    "form_submit",
}
CONSUMED_ADDITIONAL_FIELDS = {
    "category": "app.category",
    "template": "app.template",
    "platforms": "app.platforms",
    "keywords": "store_metadata.keywords",
    "support_url": "store_metadata.support_url",
    "domain_h5_url": "store_metadata.domain_h5_url",
    "primary_color": "visual.primary_color",
    "style": "visual.style",
}
SENSITIVE_KEY_PATTERN = re.compile(
    r"(cookie|csrf|token|secret|password|passwd|credential|auth|session|mfa|certificate|provision|asc|app[_-]?store)",
    re.IGNORECASE,
)
REJECTED_KEY_PATTERN = re.compile(r"(script|command|shell|exec|private_key)", re.IGNORECASE)


def slugify(value: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return text[:40] or "app"


def bundle_id(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]", "", value.lower()) or "app"
    if not slug[0].isalpha():
        slug = f"app{slug}"
    return f"com.example.{slug}"


def load_profile(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("PackageProfile root must be a JSON object")
    return data


def normalize_platforms(value: Any) -> list[str]:
    if isinstance(value, str):
        raw = [value]
    elif isinstance(value, list):
        raw = value
    else:
        return ["android"]
    platforms = [str(item).lower() for item in raw if str(item).lower() in {"android", "ios"}]
    return platforms or ["android"]


def classify_additional_fields(
    fields: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    consumed: dict[str, Any] = {}
    preserved: dict[str, Any] = {}
    classifications: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []

    for key, value in sorted(fields.items()):
        if SENSITIVE_KEY_PATTERN.search(key):
            blocker = {
                "code": "sensitive_auth_field",
                "field": f"additionalFields.{key}",
                "classification": "redact",
                "severity": "blocker",
                "message": "Sensitive auth/account material is not accepted by PackageProfile runtime.",
                "redaction": {"strategy": "value_omitted", "placeholder": "<redacted>"},
            }
            blockers.append(blocker)
            classifications.append({**blocker, "value_included": False})
        elif REJECTED_KEY_PATTERN.search(key):
            classifications.append(
                {
                    "field": f"additionalFields.{key}",
                    "classification": "reject",
                    "severity": "warning",
                    "message": "Executable or private-key shaped additional field is rejected.",
                    "value_included": False,
                }
            )
        elif key in CONSUMED_ADDITIONAL_FIELDS:
            consumed[key] = value
            classifications.append(
                {
                    "field": f"additionalFields.{key}",
                    "classification": "consume",
                    "target": CONSUMED_ADDITIONAL_FIELDS[key],
                    "severity": "info",
                    "value_included": True,
                }
            )
        else:
            preserved[key] = value
            classifications.append(
                {
                    "field": f"additionalFields.{key}",
                    "classification": "preserve",
                    "target": "package_profile.additionalFields",
                    "severity": "info",
                    "value_included": True,
                }
            )

    return consumed, preserved, classifications, blockers


def build_appspec(profile: dict[str, Any], consumed: dict[str, Any], preserved: dict[str, Any]) -> dict[str, Any]:
    name = str(profile.get("name") or profile.get("projectName") or "Package App").strip()
    internal_name = slugify(str(profile.get("packageIdentity", {}).get("dartPackageName") or name))
    category = str(consumed.get("category") or profile.get("category") or "utility")
    if category not in APP_CATEGORIES:
        category = "utility"
    template = str(consumed.get("template") or profile.get("template") or "single_tool_utility")
    if template not in TEMPLATES:
        template = "single_tool_utility"

    short_description = str(profile.get("description") or f"{name} mobile app")[:80]
    platforms = normalize_platforms(consumed.get("platforms") or profile.get("platforms"))
    links = profile.get("links") if isinstance(profile.get("links"), dict) else {}
    assets = profile.get("assets") if isinstance(profile.get("assets"), dict) else {}

    appspec = {
        "version": 1,
        "name": internal_name,
        "app": {
            "display_name": name[:30],
            "category": category,
            "template": template,
            "platforms": platforms,
            "bundle_id_hint": str(profile.get("bundleId") or bundle_id(internal_name)),
        },
        "user_value": str(profile.get("description") or short_description),
        "pages": [{"id": "home", "title": name[:30], "purpose": short_description}],
        "flows": [{"id": "main_flow", "steps": ["open_home", "complete_core_task", "see_result"]}],
        "permissions": [],
        "assets": {
            "icon": "provided" if assets.get("logo") else "required",
            "launch_image": "provided" if assets.get("launchImage") else "required",
            "screenshots_min": 3,
        },
        "store_metadata": {
            "short_description": short_description,
            "privacy_notes": "Generated from sanitized PackageProfile input; no auth material is accepted.",
            "keywords": consumed.get("keywords") if isinstance(consumed.get("keywords"), list) else [category, template],
            "privacy_policy_url": str(links.get("privacyPolicy") or ""),
            "user_agreement_url": str(links.get("userAgreement") or ""),
            "support_url": str(consumed.get("support_url") or links.get("supportUrl") or ""),
            "domain_h5_url": str(consumed.get("domain_h5_url") or links.get("domainH5Url") or ""),
        },
        "acceptance": [
            "PackageProfile sample parses without credentials",
            "AppSpec fields are derived from direct and consumed additional fields",
            "Sensitive auth fields emit typed blockers and redaction report",
        ],
        "visual": {
            "primary_color": str(consumed.get("primary_color") or profile.get("theme") or "#1E88E5"),
            "style": str(consumed.get("style") or "modern"),
        },
        "package_profile": {
            "schema_version": "package-profile-runtime.v1",
            "source": "sanitized_local_sample",
            "preserved_additional_fields": preserved,
        },
    }
    return appspec


def build_pipeline(
    profile: dict[str, Any],
    appspec: dict[str, Any],
    preserved: dict[str, Any],
    classifications: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": "package-pipeline-runtime.v1",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "status": "blocked" if blockers else "ready",
        "profile_ref": {
            "name": profile.get("name") or profile.get("projectName"),
            "source_type": profile.get("sourceType", "sanitized_sample"),
        },
        "appspec_ref": {
            "name": appspec["name"],
            "display_name": appspec["app"]["display_name"],
            "platforms": appspec["app"]["platforms"],
        },
        "stages": [
            {
                "stage_id": "package_profile_parse",
                "status": "pass",
                "evidence": "PackageProfile JSON parsed and normalized.",
            },
            {
                "stage_id": "additional_fields_classification",
                "status": "blocked" if blockers else "pass",
                "consume": sum(1 for item in classifications if item["classification"] == "consume"),
                "preserve": sum(1 for item in classifications if item["classification"] == "preserve"),
                "reject": sum(1 for item in classifications if item["classification"] == "reject"),
                "redact": sum(1 for item in classifications if item["classification"] == "redact"),
                "preserved_fields": sorted(preserved),
            },
            {
                "stage_id": "appspec_mapping",
                "status": "pass",
                "evidence": "AppSpec/Pipeline runtime bridge emitted deterministic output.",
            },
        ],
        "blockers": blockers,
    }


def convert_profile(profile_path: Path, output_dir: Path) -> dict[str, Any]:
    profile = load_profile(profile_path)
    additional_fields = profile.get("additionalFields") or {}
    if not isinstance(additional_fields, dict):
        raise ValueError("PackageProfile additionalFields must be an object when present")

    consumed, preserved, classifications, blockers = classify_additional_fields(additional_fields)
    appspec = build_appspec(profile, consumed, preserved)
    pipeline = build_pipeline(profile, appspec, preserved, classifications, blockers)
    redaction_report = {
        "schema_version": "package-profile-redaction-report.v1",
        "status": "blocked" if blockers else "pass",
        "additional_field_classifications": classifications,
        "preserved_additional_fields": preserved,
        "blockers": blockers,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    appspec_path = output_dir / "appspec.json"
    pipeline_path = output_dir / "package_pipeline.json"
    redaction_path = output_dir / "redaction_report.json"
    appspec_path.write_text(json.dumps(appspec, indent=2, ensure_ascii=False), encoding="utf-8")
    pipeline_path.write_text(json.dumps(pipeline, indent=2, ensure_ascii=False), encoding="utf-8")
    redaction_path.write_text(json.dumps(redaction_report, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "status": pipeline["status"],
        "appspec_path": str(appspec_path),
        "pipeline_path": str(pipeline_path),
        "redaction_report_path": str(redaction_path),
        "classification_counts": pipeline["stages"][1],
        "blocker_count": len(blockers),
    }


RAW_PROMPT_PATTERNS = (
    re.compile(r"生成一个|帮助(用户|业务)|不能出现|风格|核心功能|；|。"),
    re.compile(r"[\u4e00-\u9fff].{8,}"),
)
VALID_BUNDLE_ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
STALE_ASSET_TERMS = ("pomodoro", "tomato", "timer", "android", "google play")
SIMULATOR_PREVIEW_LANE = "unsigned_simulator_preview"


def _string_values(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        values: list[str] = []
        for item in value.values():
            values.extend(_string_values(item))
        return values
    if isinstance(value, list):
        values = []
        for item in value:
            values.extend(_string_values(item))
        return values
    return []


def contains_raw_prompt_leak(value: Any) -> bool:
    return any(pattern.search(text) for text in _string_values(value) for pattern in RAW_PROMPT_PATTERNS)


def _clean_display_name(profile: dict[str, Any]) -> str:
    for key in ("display_name", "displayName", "product_name", "productName", "name", "projectName"):
        value = str(profile.get(key) or "").strip()
        if value and not contains_raw_prompt_leak(value):
            return value[:40]
    haystack = " ".join(_string_values(profile))
    match = re.search(r"WorkTrip\s+Companion", haystack, re.IGNORECASE)
    if match:
        return "WorkTrip Companion"
    return "Simulator Preview App"


def _safe_bundle_id(display_name: str, profile: dict[str, Any]) -> str:
    candidate = str(profile.get("bundle_id") or profile.get("bundleId") or "").strip()
    if candidate and VALID_BUNDLE_ID_PATTERN.match(candidate) and not contains_raw_prompt_leak(candidate):
        return candidate
    compact = re.sub(r"[^A-Za-z0-9]+", "", display_name)
    if not compact or not compact[0].isalpha():
        compact = f"App{compact}"
    return f"com.jufeng.preview.{compact[0].lower() + compact[1:]}"


def normalize_ios_simulator_package_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """Normalize PackageProfile for the simulator-complete iOS lane.

    Issue #88 explicitly accepts simulator completeness and rejects signed-IPA /
    App Store submission requirements.  The normalized profile therefore uses a
    precise `unsigned_simulator_preview` lane while still rejecting raw prompt
    leakage and cross-platform APK/Android acceptance contamination.
    """
    display_name = _clean_display_name(profile)
    bundle = _safe_bundle_id(display_name, profile)
    category = str(profile.get("category") or "travel").strip() or "utility"
    acceptance = [
        "iOS simulator app builds successfully",
        "iOS simulator app launches to first screen",
        "four real simulator screenshots are captured and referenced by sha256",
        "review assets match the app domain and screenshot evidence",
    ]
    return {
        "schema_version": "gapp-ios-simulator-package-profile.v1",
        "display_name": display_name,
        "bundle_id": bundle,
        "platforms": ["ios"],
        "lane": SIMULATOR_PREVIEW_LANE,
        "category": category,
        "acceptance": acceptance,
        "app_store_submission": "out_of_scope",
        "device_signing": "not_required_for_simulator",
        "source_policy": "normalized_from_package_profile_without_raw_prompt_fields",
    }


def _add_blocker(blockers: list[dict[str, Any]], code: str, message: str, *, field: str | None = None, severity: str = "P0") -> None:
    blockers.append({"code": code, "severity": severity, "field": field, "message": message})


def evaluate_package_run_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Fail-closed simulator PackageProfile→EvidencePack consistency gate.

    The gate is intentionally semantic and contract-level: it catches the exact
    WorkTrip failure mode where real simulator screenshots were paired with
    Pomodoro/Android review assets and a contradictory delivery-pass manifest.
    """
    blockers: list[dict[str, Any]] = []
    raw_profile = manifest.get("package_profile")
    raw_evidence_pack = manifest.get("evidence_pack")
    raw_delivery = manifest.get("delivery_manifest")
    profile: dict[str, Any] = raw_profile if isinstance(raw_profile, dict) else {}
    evidence_pack: dict[str, Any] = raw_evidence_pack if isinstance(raw_evidence_pack, dict) else {}
    delivery: dict[str, Any] = raw_delivery if isinstance(raw_delivery, dict) else {}
    raw_review_assets = evidence_pack.get("review_assets")
    raw_screenshots = evidence_pack.get("screenshots")
    review_assets: dict[str, Any] = raw_review_assets if isinstance(raw_review_assets, dict) else {}
    screenshots: list[Any] = raw_screenshots if isinstance(raw_screenshots, list) else []

    if profile.get("lane") != SIMULATOR_PREVIEW_LANE:
        _add_blocker(blockers, "ios_lane_not_simulator_preview", "iOS package lane must be unsigned_simulator_preview for this scope.", field="package_profile.lane")
    bundle = str(profile.get("bundle_id") or "")
    if not VALID_BUNDLE_ID_PATTERN.match(bundle):
        _add_blocker(blockers, "invalid_bundle_id", "Bundle id must be a legal reverse-DNS identifier.", field="package_profile.bundle_id")
    for field in ("display_name", "bundle_id", "store_listing", "screenshot_captions"):
        if contains_raw_prompt_leak(profile.get(field)):
            _add_blocker(blockers, "raw_prompt_leak", f"Raw prompt leaked into {field}.", field=f"package_profile.{field}")
    acceptance_text = "\n".join(_string_values(profile.get("acceptance"))).lower()
    if "apk" in acceptance_text or "android" in acceptance_text:
        _add_blocker(blockers, "ios_acceptance_mentions_apk_or_android", "iOS simulator profile acceptance must not mention APK/Android.", field="package_profile.acceptance")

    if len(screenshots) < 4:
        _add_blocker(blockers, "simulator_screenshot_count_too_low", "Simulator preview package must carry at least four screenshot refs.", field="evidence_pack.screenshots")
    for index, shot in enumerate(screenshots):
        if not isinstance(shot, dict) or not shot.get("role") or not shot.get("sha256") or not shot.get("dimensions"):
            _add_blocker(blockers, "screenshot_ref_incomplete", "Each screenshot ref must include role, sha256, and dimensions.", field=f"evidence_pack.screenshots[{index}]", severity="P1")

    domain_terms = {str(term).lower() for term in profile.get("domain_terms", []) if str(term).strip()}
    if not domain_terms:
        domain_terms = set(re.findall(r"[a-zA-Z]{4,}", str(profile.get("display_name") or "").lower()))
    review_blob = "\n".join(_string_values(review_assets)).lower()
    stale_terms = sorted(term for term in STALE_ASSET_TERMS if term in review_blob and term not in domain_terms)
    if stale_terms:
        _add_blocker(blockers, "stale_review_asset_domain", f"Review assets contain stale/cross-domain terms: {', '.join(stale_terms)}", field="evidence_pack.review_assets")
    if domain_terms and review_blob and not any(term in review_blob for term in domain_terms):
        _add_blocker(blockers, "review_assets_not_bound_to_domain", "Review assets do not reference the normalized app domain terms.", field="evidence_pack.review_assets")
    if review_assets and not review_assets.get("screenshot_bindings"):
        _add_blocker(blockers, "review_assets_missing_screenshot_bindings", "Review assets must bind to real screenshot role + sha256 evidence.", field="evidence_pack.review_assets.screenshot_bindings")

    claims = "\n".join(_string_values(delivery)).lower()
    upstream_status = str(manifest.get("upstream_status") or "").lower()
    if blockers and ("qa: pass" in claims or "qa pass" in claims or "vision qa: pass" in claims or upstream_status in {"fail", "blocked"} and str(delivery.get("status", "")).lower() == "pass"):
        _add_blocker(blockers, "delivery_claim_conflicts_with_gate", "Delivery/product manifest must not claim pass when package evidence gate is blocked.", field="delivery_manifest")

    return {
        "schema_version": "gapp-package-run-gate.v1",
        "status": "pass" if not blockers else "blocked",
        "verdict": "pass" if not blockers else "blocked",
        "lane": profile.get("lane"),
        "blockers": blockers,
        "blocker_count": len(blockers),
        "claim_boundary": "Simulator-complete is sufficient for this scope; signed IPA/App Store submission remains out of scope.",
    }


def build_package_run_manifest(
    *,
    package_profile: dict[str, Any],
    generated_project: dict[str, Any] | None = None,
    simulator_app: dict[str, Any] | None = None,
    screenshots: list[dict[str, Any]] | None = None,
    review_assets: dict[str, Any] | None = None,
    delivery_manifest: dict[str, Any] | None = None,
    upstream_status: str | None = None,
) -> dict[str, Any]:
    normalized = normalize_ios_simulator_package_profile(package_profile)
    payload = {
        "schema_version": "gapp-package-run-manifest.v1",
        "package_profile": normalized,
        "generated_project": generated_project or {},
        "simulator_app": simulator_app or {},
        "evidence_pack": {
            "schema_version": "gapp-evidence-pack.v2",
            "screenshots": screenshots or [],
            "review_assets": review_assets or {},
        },
        "delivery_manifest": delivery_manifest or {},
        "upstream_status": upstream_status or "unknown",
    }
    gate = evaluate_package_run_manifest(payload)
    payload["package_run_gate"] = gate
    payload["status"] = gate["status"]
    payload["verdict"] = gate["verdict"]
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert sanitized PackageProfile JSON to AppSpec/Pipeline evidence")
    parser.add_argument("profile", help="Path to sanitized PackageProfile JSON")
    parser.add_argument("--output-dir", required=True, help="Directory for AppSpec/Pipeline/redaction outputs")
    parser.add_argument("--summary-json", action="store_true", help="Print machine-readable summary JSON")
    args = parser.parse_args()

    summary = convert_profile(Path(args.profile), Path(args.output_dir))
    if args.summary_json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"PackageProfile bridge status: {summary['status']}")


if __name__ == "__main__":
    main()
