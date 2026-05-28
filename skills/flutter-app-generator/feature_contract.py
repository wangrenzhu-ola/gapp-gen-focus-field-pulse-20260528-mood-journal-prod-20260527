#!/usr/bin/env python3
"""Build Story #185 feature inventory and per-feature acceptance plan."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


BLOCKER_MISSING_RUNTIME_SURFACE = "missing_runtime_surface"
BLOCKER_METADATA_ONLY_CLAIM = "metadata_only_claim"
BLOCKER_SCREENSHOT_ONLY_CLAIM = "screenshot_only_claim"
BLOCKER_MISSING_ENTRY_POINT = "missing_entry_point"
BLOCKER_MISSING_EXPECTED_EVIDENCE = "missing_expected_evidence"
BLOCKER_UNSUPPORTED_TEMPLATE_SURFACE = "unsupported_template_surface"

TEMPLATE_RUNTIME_SIGNALS = {
    "timer_tracker": ["25:00", "Start", "Pause", "Reset", "Complete!"],
    "quiz_game": ["score", "question"],
    "form_submit": ["Form", "Submit"],
    "media_viewer": ["PageView", "Image"],
    "single_tool_utility": ["Scaffold"],
    "list_detail": ["ListView"],
}


def load_structured(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix in {".yaml", ".yml"}:
        if yaml is None:
            raise RuntimeError("PyYAML is required for YAML AppSpec input")
        return yaml.safe_load(text)
    return json.loads(text)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def slugify(value: str) -> str:
    text = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return text or "feature"


def read_optional(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def runtime_widgets(main_dart: str) -> list[str]:
    names = sorted(set(re.findall(r"\b([A-Z][A-Za-z0-9_]*(?:Page|Tab|Shell|App|Widget))\b", main_dart)))
    return names


def runtime_routes(main_dart: str) -> list[str]:
    routes = sorted(set(re.findall(r"['\"](/[^'\"]*)['\"]", main_dart)))
    if "home:" in main_dart and "/" not in routes:
        routes.insert(0, "/")
    return routes


def template_runtime_signals(template: str) -> list[str]:
    return TEMPLATE_RUNTIME_SIGNALS.get(template, [])


def screenshot_refs(review_assets_dir: Path) -> list[str]:
    screenshots = review_assets_dir / "screenshots"
    if not screenshots.is_dir():
        return []
    return [str(p.relative_to(review_assets_dir)) for p in sorted(screenshots.glob("*.md"))]


def review_asset_refs(review_assets_dir: Path) -> list[str]:
    refs = []
    for name in ["manifest.json", "metadata_bundle.json", "material_pack_precheck.json", "consistency_risks.json"]:
        if (review_assets_dir / name).is_file():
            refs.append(name)
    refs.extend(screenshot_refs(review_assets_dir))
    return refs


def derive_functions(appspec: dict[str, Any]) -> list[dict[str, Any]]:
    app = appspec.get("app", {})
    template = app.get("template", "single_tool_utility")
    display_name = app.get("display_name") or appspec.get("name") or "Generated App"
    user_value = appspec.get("user_value") or display_name
    flows = appspec.get("flows") or []

    functions: list[dict[str, Any]] = [
        {
            "id": f"{slugify(template)}-primary-flow",
            "user_visible_name": display_name,
            "description": user_value,
            "appspec_refs": ["app.display_name", "app.template", "user_value", "flows"],
            "flow_steps": flows[0].get("steps", ["open_home", "interact", "see_result"]) if flows else ["open_home", "interact", "see_result"],
            "template": template,
            "expected_runtime_signals": template_runtime_signals(template),
        }
    ]

    for index, criterion in enumerate(appspec.get("acceptance") or [], start=1):
        functions.append(
            {
                "id": f"acceptance-{index}",
                "user_visible_name": str(criterion),
                "description": str(criterion),
                "appspec_refs": [f"acceptance[{index - 1}]"],
                "flow_steps": ["open_home", "perform_primary_action", "observe_result"],
                "template": template,
                "expected_runtime_signals": template_runtime_signals(template)[:2],
            }
        )
    return functions


def build_contracts(
    *,
    appspec_path: Path,
    project_dir: Path,
    review_assets_dir: Path,
    output_dir: Path,
) -> dict[str, Any]:
    appspec = load_structured(appspec_path)
    app = appspec.get("app", {})
    main_dart_path = project_dir / "lib" / "main.dart"
    main_dart = read_optional(main_dart_path)
    review_refs = review_asset_refs(review_assets_dir)
    screenshots = screenshot_refs(review_assets_dir)
    widgets = runtime_widgets(main_dart)
    routes = runtime_routes(main_dart)
    platforms = app.get("platforms") or ["android"]

    inventory: list[dict[str, Any]] = []
    plan: list[dict[str, Any]] = []

    for fn in derive_functions(appspec):
        blockers: list[str] = []
        expected_signals = fn["expected_runtime_signals"]
        matched_signals = [signal for signal in expected_signals if signal in main_dart]
        unsupported_template = fn["template"] not in TEMPLATE_RUNTIME_SIGNALS

        if not main_dart or not matched_signals:
            blockers.append(BLOCKER_MISSING_RUNTIME_SURFACE)
        if unsupported_template:
            blockers.append(BLOCKER_UNSUPPORTED_TEMPLATE_SURFACE)
        if not fn.get("appspec_refs"):
            blockers.append(BLOCKER_METADATA_ONLY_CLAIM)
        if screenshots and not matched_signals:
            blockers.append(BLOCKER_SCREENSHOT_ONLY_CLAIM)

        runtime_surface = {
            "project_dir": str(project_dir),
            "main_dart": str(main_dart_path),
            "routes": routes,
            "widgets": widgets,
            "matched_signals": matched_signals,
        }
        sources = {
            "appspec": [{"path": str(appspec_path), "refs": fn["appspec_refs"]}],
            "review_assets": [{"path": str(review_assets_dir / ref), "ref": ref} for ref in review_refs],
            "generated_project": [{"path": str(main_dart_path), "refs": matched_signals, "widgets": widgets, "routes": routes}],
            "screenshots": [{"path": str(review_assets_dir / ref), "ref": ref, "type": "brief"} for ref in screenshots],
        }

        inventory.append(
            {
                "id": fn["id"],
                "user_visible_name": fn["user_visible_name"],
                "description": fn["description"],
                "sources": sources,
                "runtime_surface": runtime_surface,
                "platform_coverage": {platform: "implemented" if platform == "android" else "blocked_story_164_required" for platform in platforms},
                "status": "blocked" if blockers else "ready",
                "blocker_codes": blockers,
            }
        )

        entry_point = routes[0] if routes else None
        expected_evidence = [
            {"type": "source_signal", "path": str(main_dart_path), "signals": matched_signals},
            {"type": "review_asset", "path": str(review_assets_dir / "manifest.json")},
        ]
        plan_blockers = list(blockers)
        if not entry_point:
            plan_blockers.append(BLOCKER_MISSING_ENTRY_POINT)
        if not matched_signals:
            plan_blockers.append(BLOCKER_MISSING_EXPECTED_EVIDENCE)
        plan.append(
            {
                "function_id": fn["id"],
                "entry_point": entry_point,
                "action_steps": fn["flow_steps"],
                "expected_evidence": expected_evidence,
                "platforms": platforms,
                "blocker_codes": sorted(set(plan_blockers)),
                "source_trace": sources,
            }
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    inventory_doc = {
        "schema_version": "feature-inventory.v1",
        "source_appspec": str(appspec_path),
        "features": inventory,
    }
    plan_doc = {
        "schema_version": "feature-acceptance-plan.v1",
        "source_inventory": str(output_dir / "feature_inventory.json"),
        "functions": plan,
    }
    (output_dir / "feature_inventory.json").write_text(json.dumps(inventory_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "feature_acceptance_plan.json").write_text(json.dumps(plan_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "inventory_path": str(output_dir / "feature_inventory.json"),
        "acceptance_plan_path": str(output_dir / "feature_acceptance_plan.json"),
        "feature_count": len(inventory),
        "blocked_feature_count": sum(1 for item in inventory if item["blocker_codes"]),
        "blocker_codes": sorted({code for item in inventory for code in item["blocker_codes"]}),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build feature inventory and feature acceptance plan")
    parser.add_argument("--appspec", required=True)
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("--review-assets", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    summary = build_contracts(
        appspec_path=Path(args.appspec),
        project_dir=Path(args.project_dir),
        review_assets_dir=Path(args.review_assets),
        output_dir=Path(args.output_dir),
    )
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 1 if summary["blocked_feature_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
