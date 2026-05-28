#!/usr/bin/env python3
"""
AppSpec schema validator with missing-field report.

Usage:
    python validate.py appspec.yaml [--schema PATH]

Exit codes:
    0 - valid
    1 - validation errors (missing/invalid fields)
    2 - file not found or parse error
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

SCHEMA_PATH = Path(__file__).parent.parent.parent / "docs" / "appspec-schema.json"

# Critical fields that block generation if missing
CRITICAL_FIELDS = [
    "version",
    "name",
    "app.display_name",
    "app.category",
    "app.template",
    "app.platforms",
    "app.bundle_id_hint",
    "pages",
    "flows",
    "assets.icon",
    "assets.launch_image",
    "store_metadata.short_description",
    "acceptance",
]


def resolve_path(data: dict, dotpath: str):
    """Resolve a dot-separated path in a nested dict. Returns (found, value)."""
    parts = dotpath.split(".")
    current = data
    for part in parts:
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def validate_appspec(data: dict) -> dict:
    """Validate appspec data. Returns a report dict."""
    missing = []
    warnings = []

    for field in CRITICAL_FIELDS:
        found, value = resolve_path(data, field)
        if not found:
            missing.append(field)
        elif isinstance(value, (list, str)) and len(value) == 0:
            missing.append(f"{field} (empty)")

    # Advisory checks
    if not resolve_path(data, "user_value")[0]:
        warnings.append("user_value: recommended for traceability")
    if not resolve_path(data, "permissions")[0]:
        warnings.append("permissions: should be explicitly declared (use [] for none)")
    if not resolve_path(data, "store_metadata.privacy_notes")[0]:
        warnings.append("store_metadata.privacy_notes: required for store submission")

    # Visual/domain advisory checks
    if not resolve_path(data, "visual")[0]:
        warnings.append("visual: recommended for product-tier UI generation")
    else:
        found_color, color_val = resolve_path(data, "visual.primary_color")
        if found_color and color_val:
            import re
            if not re.match(r"^#[0-9A-Fa-f]{6}$", str(color_val)):
                warnings.append("visual.primary_color: invalid hex format (expected #RRGGBB)")
        found_style, style_val = resolve_path(data, "visual.style")
        if found_style and style_val not in ("modern", "classic", "bold"):
            warnings.append("visual.style: must be one of modern, classic, bold")
    if not resolve_path(data, "domain")[0]:
        warnings.append("domain: recommended for rich sample data in generated UI")

    # Safety review advisory checks
    sr_found, sr_value = resolve_path(data, "safety_review")
    if sr_found and isinstance(sr_value, dict):
        sr_required = ["risk_level", "risk_categories", "matched_kb_refs", "required_checks", "manual_review_required", "blockers"]
        for sf in sr_required:
            if sf not in sr_value:
                warnings.append(f"safety_review.{sf}: required sub-field missing")
        if sr_value.get("manual_review_required") and sr_value.get("blockers"):
            warnings.append(
                f"safety_review: manual review required with {len(sr_value['blockers'])} blocker(s) — "
                "gate decision is enforced by compiler, not validator"
            )

    is_valid = len(missing) == 0
    report = {
        "valid": is_valid,
        "blocker": not is_valid,
        "missing_critical_fields": missing,
        "warnings": warnings,
        "field_coverage": f"{len(CRITICAL_FIELDS) - len(missing)}/{len(CRITICAL_FIELDS)}",
    }
    return report


def main():
    parser = argparse.ArgumentParser(description="Validate Flutter AppSpec")
    parser.add_argument("file", help="Path to appspec.yaml or appspec.json")
    parser.add_argument("--json", action="store_true", help="Output report as JSON")
    args = parser.parse_args()

    filepath = Path(args.file)
    if not filepath.exists():
        print(f"ERROR: File not found: {filepath}", file=sys.stderr)
        sys.exit(2)

    try:
        content = filepath.read_text(encoding="utf-8")
        if filepath.suffix in (".yaml", ".yml"):
            data = yaml.safe_load(content)
        else:
            data = json.loads(content)
    except Exception as e:
        print(f"ERROR: Failed to parse {filepath}: {e}", file=sys.stderr)
        sys.exit(2)

    report = validate_appspec(data)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        if report["valid"]:
            print(f"PASS: AppSpec is valid. Coverage: {report['field_coverage']}")
        else:
            print(f"BLOCKED: Missing critical fields ({report['field_coverage']} coverage):")
            for f in report["missing_critical_fields"]:
                print(f"  - {f}")
        if report["warnings"]:
            print("Warnings:")
            for w in report["warnings"]:
                print(f"  - {w}")

    sys.exit(0 if report["valid"] else 1)


if __name__ == "__main__":
    main()
