"""Tests for prd_generator module (U1)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PRD_GEN_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "prd_generator.py"


def _load_prd_generator():
    spec = importlib.util.spec_from_file_location("prd_generator", PRD_GEN_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def prd_gen():
    return _load_prd_generator()


def _make_appspec(page_count: int = 5, with_style_guide: bool = True, with_data_model: bool = True) -> dict:
    pages = []
    for i in range(page_count):
        pages.append({
            "id": f"page_{i:02d}",
            "title": f"Page {i} Title",
            "purpose": f"Purpose for page {i}",
            "must_show": [f"widget_{i}_a", f"widget_{i}_b"] if i > 0 else [],
        })

    appspec: dict = {
        "app": {"display_name": "Test App", "platforms": ["android", "ios"]},
        "pages": pages,
        "flows": [{"id": "main_flow", "steps": ["page_00", "page_01", "page_02"]}],
        "user_value": "Test user value",
    }

    if with_data_model:
        appspec["data_model"] = {
            "persistence": "sqlite",
            "entities": [
                {"name": "Task", "fields": ["title", "completed"]},
                {"name": "Category", "fields": ["name", "color"]},
                {"name": "Settings", "fields": ["theme", "notifications"]},
            ],
        }

    if with_style_guide:
        appspec["style_guide"] = {
            "colors": {"primary": "#FF5722", "accent": "#03A9F4", "background": "#1A1A2E"},
            "typography": {"title": "Inter Bold 28", "body": "Inter Regular 16"},
            "components": ["custom_card", "gradient_button"],
            "navigation": "bottom_tab_bar",
        }

    return appspec


class TestGeneratePRDHappyPath:
    def test_five_page_appspec_generates_prd_with_correct_structure(self, prd_gen):
        appspec = _make_appspec(page_count=5)
        result = prd_gen.generate_prd(appspec, style_guide=appspec.get("style_guide"))

        assert "prd" in result
        assert "file_blueprint" in result
        assert "page_data_matrix" in result
        prd = result["prd"]
        assert prd["page_count"] >= 5
        assert prd["file_count"] >= 15
        assert len(result["page_data_matrix"]) >= 5

    def test_five_page_generates_data_models(self, prd_gen):
        appspec = _make_appspec(page_count=5)
        result = prd_gen.generate_prd(appspec, style_guide=appspec.get("style_guide"))

        prd = result["prd"]
        assert prd["data_model"]["persistence"] == "sqlite"
        assert len(prd["data_model"]["entities"]) >= 3

    def test_file_blueprint_has_minimum_files(self, prd_gen):
        appspec = _make_appspec(page_count=5)
        result = prd_gen.generate_prd(appspec, style_guide=appspec.get("style_guide"))

        blueprint = result["file_blueprint"]
        assert len(blueprint) >= 15
        paths = [f["path"] for f in blueprint]
        assert "lib/main.dart" in paths
        assert "lib/app/routes.dart" in paths
        assert "lib/app/theme.dart" in paths

    def test_style_guide_colors_in_design_spec(self, prd_gen):
        appspec = _make_appspec(page_count=5, with_style_guide=True)
        result = prd_gen.generate_prd(appspec, style_guide=appspec["style_guide"])

        design = result["design_spec"]
        assert design["colors"]["primary"] == "#FF5722"
        assert design["colors"]["accent"] == "#03A9F4"
        assert "Inter Bold 28" in design["typography"]["title"]

    def test_output_dir_writes_files(self, prd_gen, tmp_path):
        appspec = _make_appspec(page_count=5)
        output_dir = tmp_path / "pipeline_state"
        prd_gen.generate_prd(appspec, style_guide=appspec.get("style_guide"), output_dir=output_dir)

        assert (output_dir / "prd.json").exists()
        assert (output_dir / "file_blueprint.json").exists()
        assert (output_dir / "page_data_matrix.json").exists()

        prd = json.loads((output_dir / "prd.json").read_text())
        assert prd["schema_version"] == "gapp-prd.v1"

        blueprint = json.loads((output_dir / "file_blueprint.json").read_text())
        assert len(blueprint) >= 15


class TestGeneratePRDEdgeCases:
    def test_page_with_empty_must_show_marked_ui_only(self, prd_gen):
        appspec = _make_appspec(page_count=3, with_data_model=True)
        appspec["pages"][0]["must_show"] = []
        result = prd_gen.generate_prd(appspec, style_guide=appspec.get("style_guide"))

        contracts = result["functional_contracts"]
        page_0_contract = next(c for c in contracts if c["page_id"] == "page_00")
        assert page_0_contract["type"] == "ui_only"

    def test_no_style_guide_generates_default_material3(self, prd_gen):
        appspec = _make_appspec(page_count=3, with_style_guide=False)
        result = prd_gen.generate_prd(appspec, style_guide=None)

        design = result["design_spec"]
        assert "Material 3" in design["framework"]
        assert design["colors"]["primary"] == "#6750A4"
        assert "Default Material 3" in design.get("note", "")

    def test_no_data_model_produces_minimal_blueprint(self, prd_gen):
        appspec = _make_appspec(page_count=3, with_data_model=False)
        result = prd_gen.generate_prd(appspec, style_guide=None)

        blueprint = result["file_blueprint"]
        paths = [f["path"] for f in blueprint]
        assert not any("models/" in p for p in paths)
        assert not any("database_service" in p for p in paths)

    def test_screen_blueprints_extend_pages(self, prd_gen):
        appspec = _make_appspec(page_count=2)
        screen_blueprints = [
            {"screen_id": "settings_screen", "purpose": "User settings", "must_show": ["theme_toggle", "notifications"]},
            {"screen_id": "profile_screen", "purpose": "User profile", "must_show": ["avatar", "name"]},
        ]
        result = prd_gen.generate_prd(appspec, style_guide=None, screen_blueprints=screen_blueprints)

        assert result["prd"]["page_count"] >= 4
        page_ids = [p["page_id"] for p in result["page_data_matrix"]]
        assert "settings_screen" in page_ids
        assert "profile_screen" in page_ids
