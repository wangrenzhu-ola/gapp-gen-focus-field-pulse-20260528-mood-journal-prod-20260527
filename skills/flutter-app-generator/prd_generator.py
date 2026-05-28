"""PRD Generator — deterministic PRD, file blueprint, and page-data matrix from AppSpec + creative outputs.

Follows the same deterministic derivation pattern as derive_feature_inventory().
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any


def _page_id(page: dict[str, Any], index: int) -> str:
    return str(page.get("id") or f"page_{index:02d}")


def _dart_class_name(page_id: str) -> str:
    parts = page_id.replace("-", "_").split("_")
    return "".join(word.capitalize() for word in parts if word) + "Screen"


def _generate_page_data_matrix(pages: list[dict[str, Any]], data_model: dict[str, Any]) -> list[dict[str, Any]]:
    persistence = data_model.get("persistence", "none") if isinstance(data_model, dict) else "none"
    entities = data_model.get("entities", []) if isinstance(data_model, dict) else []
    if not isinstance(entities, list):
        entities = []

    matrix: list[dict[str, Any]] = []
    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            continue
        pid = _page_id(page, index)
        must_show = page.get("must_show") or []
        reads: list[str] = []
        writes: list[str] = []
        for entity in entities:
            entity_name = str(entity.get("name", "")) if isinstance(entity, dict) else str(entity)
            if not entity_name:
                continue
            entity_lower = entity_name.lower()
            page_text = json.dumps(page, ensure_ascii=False).lower()
            if entity_lower in page_text:
                reads.append(entity_name)
                if any(kw in page_text for kw in ["add", "create", "edit", "update", "delete", "save"]):
                    writes.append(entity_name)

        matrix.append({
            "page_id": pid,
            "title": page.get("title") or pid.replace("_", " ").title(),
            "must_show": must_show,
            "reads_entities": reads,
            "writes_entities": writes,
            "persistence": persistence,
            "state_dependencies": reads,
        })
    return matrix


def _generate_file_blueprint(
    pages: list[dict[str, Any]],
    data_model: dict[str, Any],
    app_name: str,
) -> list[dict[str, Any]]:
    blueprint: list[dict[str, Any]] = []
    persistence = data_model.get("persistence", "none") if isinstance(data_model, dict) else "none"
    entities = data_model.get("entities", []) if isinstance(data_model, dict) else []
    if not isinstance(entities, list):
        entities = []

    blueprint.append({
        "path": "lib/main.dart",
        "role": "app_entry",
        "prd_section": "app_bootstrap",
        "description": "App entry point with MaterialApp, theme, and route configuration",
    })

    blueprint.append({
        "path": "lib/app/app.dart",
        "role": "app_shell",
        "prd_section": "app_bootstrap",
        "description": "Root widget with theme data, navigation structure, and global providers",
    })

    blueprint.append({
        "path": "lib/app/routes.dart",
        "role": "routing",
        "prd_section": "navigation",
        "description": "Named route definitions and navigation helpers",
    })

    blueprint.append({
        "path": "lib/app/theme.dart",
        "role": "theme",
        "prd_section": "design_system",
        "description": "App-wide theme: colors, typography, component styles",
    })

    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            continue
        pid = _page_id(page, index)
        class_name = _dart_class_name(pid)
        blueprint.append({
            "path": f"lib/screens/{pid}/{pid}_screen.dart",
            "role": "screen",
            "prd_section": f"page:{pid}",
            "description": f"{class_name} — {page.get('purpose', 'product screen')}",
        })
        must_show = page.get("must_show") or []
        if must_show:
            blueprint.append({
                "path": f"lib/screens/{pid}/widgets/{pid}_widgets.dart",
                "role": "widgets",
                "prd_section": f"page:{pid}",
                "description": f"Extracted widgets for {pid}: {', '.join(str(m) for m in must_show[:5])}",
            })

    if persistence != "none" and entities:
        for entity in entities:
            if not isinstance(entity, dict):
                continue
            name = entity.get("name", "")
            if not name:
                continue
            snake = name.lower().replace(" ", "_")
            blueprint.append({
                "path": f"lib/models/{snake}.dart",
                "role": "model",
                "prd_section": "data_model",
                "description": f"Data model for {name}",
            })
        if persistence == "sqlite":
            blueprint.append({
                "path": "lib/services/database_service.dart",
                "role": "service",
                "prd_section": "data_model",
                "description": "SQLite database initialization and CRUD operations",
            })
        elif persistence == "shared_preferences":
            blueprint.append({
                "path": "lib/services/storage_service.dart",
                "role": "service",
                "prd_section": "data_model",
                "description": "SharedPreferences key-value storage service",
            })
        else:
            blueprint.append({
                "path": "lib/services/data_service.dart",
                "role": "service",
                "prd_section": "data_model",
                "description": f"Data persistence service ({persistence})",
            })

    blueprint.append({
        "path": "lib/utils/constants.dart",
        "role": "utility",
        "prd_section": "design_system",
        "description": "App-wide constants: spacing, paddings, durations",
    })

    return blueprint


def _generate_functional_contracts(
    pages: list[dict[str, Any]],
    page_data_matrix: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    contracts: list[dict[str, Any]] = []
    matrix_by_id = {m["page_id"]: m for m in page_data_matrix}

    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            continue
        pid = _page_id(page, index)
        must_show = page.get("must_show") or []
        matrix_entry = matrix_by_id.get(pid, {})
        reads = matrix_entry.get("reads_entities", [])
        writes = matrix_entry.get("writes_entities", [])

        if not must_show:
            contracts.append({
                "page_id": pid,
                "type": "ui_only",
                "entry_ui": page.get("purpose") or "Static display",
                "behavior": "Display only — no state mutations",
                "state": "none",
                "persistence": "none",
                "refresh": "none",
            })
        else:
            contracts.append({
                "page_id": pid,
                "type": "interactive",
                "entry_ui": f"Renders: {', '.join(str(m) for m in must_show[:5])}",
                "behavior": f"Reads: {', '.join(reads) or 'local state'}; Writes: {', '.join(writes) or 'none'}",
                "state": f"Manages: {', '.join(must_show[:3])} state",
                "persistence": matrix_entry.get("persistence", "none"),
                "refresh": "on_state_change" if writes else "on_init",
            })

    return contracts


def _generate_state_ownership_table(
    page_data_matrix: list[dict[str, Any]],
    data_model: dict[str, Any],
) -> list[dict[str, Any]]:
    entities = data_model.get("entities", []) if isinstance(data_model, dict) else []
    if not isinstance(entities, list):
        entities = []

    table: list[dict[str, Any]] = []
    for entity in entities:
        if not isinstance(entity, dict):
            continue
        name = entity.get("name", "")
        if not name:
            continue
        writers = [m["page_id"] for m in page_data_matrix if name in m.get("writes_entities", [])]
        readers = [m["page_id"] for m in page_data_matrix if name in m.get("reads_entities", [])]
        table.append({
            "entity": name,
            "primary_writer": writers[0] if writers else "system",
            "all_writers": writers or ["system"],
            "subscribers": readers,
        })

    return table


def _generate_design_spec(style_guide: dict[str, Any] | None) -> dict[str, Any]:
    if not style_guide or not isinstance(style_guide, dict):
        return {
            "framework": "Material 3",
            "colors": {"primary": "#6750A4", "secondary": "#625B71", "background": "#FFFBFE", "surface": "#FFFBFE"},
            "typography": {"title": "Roboto Bold 24", "body": "Roboto Regular 16"},
            "corner_radius": "12dp",
            "animation_duration_ms": 300,
            "note": "Default Material 3 spec (no style_guide provided)",
        }

    colors = style_guide.get("colors", {})
    typography = style_guide.get("typography", {})
    components = style_guide.get("components", [])

    return {
        "framework": "Material 3 + Custom",
        "colors": {
            "primary": colors.get("primary", "#6750A4"),
            "accent": colors.get("accent", "#625B71"),
            "background": colors.get("background", "#FFFBFE"),
            "surface": colors.get("surface", colors.get("background", "#FFFBFE")),
        },
        "typography": {
            "title": typography.get("title", "Roboto Bold 24"),
            "body": typography.get("body", "Roboto Regular 16"),
        },
        "corner_radius": "12dp",
        "animation_duration_ms": 300,
        "custom_components": components if isinstance(components, list) else [],
        "navigation": style_guide.get("navigation", "bottom_navigation"),
    }


def generate_prd(
    appspec: dict[str, Any],
    *,
    style_guide: dict[str, Any] | None = None,
    screen_blueprints: list[dict[str, Any]] | None = None,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate a complete PRD from AppSpec + creative outputs.

    Returns a dict with keys: prd, file_blueprint, page_data_matrix,
    functional_contracts, state_ownership_table, design_spec.

    If output_dir is provided, writes JSON artifacts to disk.
    """
    app = appspec.get("app", {})
    if not isinstance(app, dict):
        app = {}
    display_name = app.get("display_name", "Untitled App")
    pages = appspec.get("pages") or []
    if not isinstance(pages, list):
        pages = []
    data_model = appspec.get("data_model") or {}

    if screen_blueprints:
        for bp in screen_blueprints:
            if not isinstance(bp, dict):
                continue
            bp_id = str(bp.get("screen_id", ""))
            existing_ids = {_page_id(p, i) for i, p in enumerate(pages) if isinstance(p, dict)}
            if bp_id and bp_id not in existing_ids:
                pages.append({
                    "id": bp_id,
                    "title": bp_id.replace("_", " ").title(),
                    "purpose": bp.get("purpose", ""),
                    "must_show": bp.get("must_show", []),
                })

    page_data_matrix = _generate_page_data_matrix(pages, data_model)
    file_blueprint = _generate_file_blueprint(pages, data_model, display_name)
    functional_contracts = _generate_functional_contracts(pages, page_data_matrix)
    state_ownership_table = _generate_state_ownership_table(page_data_matrix, data_model)
    design_spec = _generate_design_spec(style_guide)

    prd = {
        "schema_version": "gapp-prd.v1",
        "app_name": display_name,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "page_count": len(page_data_matrix),
        "file_count": len(file_blueprint),
        "pages": page_data_matrix,
        "design_spec": design_spec,
        "functional_contracts": functional_contracts,
        "state_ownership_table": state_ownership_table,
        "data_model": {
            "persistence": data_model.get("persistence", "none") if isinstance(data_model, dict) else "none",
            "entities": data_model.get("entities", []) if isinstance(data_model, dict) else [],
        },
    }

    result = {
        "prd": prd,
        "file_blueprint": file_blueprint,
        "page_data_matrix": page_data_matrix,
        "functional_contracts": functional_contracts,
        "state_ownership_table": state_ownership_table,
        "design_spec": design_spec,
    }

    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "prd.json").write_text(
            json.dumps(prd, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (output_dir / "file_blueprint.json").write_text(
            json.dumps(file_blueprint, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (output_dir / "page_data_matrix.json").write_text(
            json.dumps(page_data_matrix, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    return result
