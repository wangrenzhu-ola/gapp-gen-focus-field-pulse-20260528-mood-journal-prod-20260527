"""Tests for pipeline_stages module (U2)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PIPELINE_STAGES_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "pipeline_stages.py"


def _load_pipeline_stages():
    spec = importlib.util.spec_from_file_location("pipeline_stages", PIPELINE_STAGES_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def ps():
    return _load_pipeline_stages()


def _always_pass_gate(project_dir: Path, context: dict) -> "GateResult":
    mod = _load_pipeline_stages()
    return mod.GateResult(passed=True, warnings=["all good"])


def _always_fail_gate(project_dir: Path, context: dict) -> "GateResult":
    mod = _load_pipeline_stages()
    return mod.GateResult(passed=False, errors=["flutter analyze found 3 errors"])


def _fail_then_pass_gate(project_dir: Path, context: dict) -> "GateResult":
    mod = _load_pipeline_stages()
    counter_file = project_dir / ".gate_counter"
    count = int(counter_file.read_text()) if counter_file.exists() else 0
    count += 1
    counter_file.write_text(str(count))
    if count < 2:
        return mod.GateResult(passed=False, errors=["first attempt fails"])
    return mod.GateResult(passed=True)


class TestPipelineAllStagesPass:
    def test_all_stages_pass_returns_pass_verdict(self, ps, tmp_path):
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        state_dir = tmp_path / "pipeline_state"
        prd_path = tmp_path / "prd.json"
        prd_path.write_text("{}")
        bp_path = tmp_path / "file_blueprint.json"
        bp_path.write_text("[]")

        stages = [
            ps.PipelineStage(name="stage_1", brief_template="Stage 1: {prd_path}", gate_function=_always_pass_gate),
            ps.PipelineStage(name="stage_2", brief_template="Stage 2: {prd_path}", gate_function=_always_pass_gate),
            ps.PipelineStage(name="stage_3", brief_template="Stage 3: {prd_path}", gate_function=_always_pass_gate),
        ]

        result = ps.run_pipeline(
            stages,
            project_dir=project_dir,
            pipeline_state_dir=state_dir,
            prd_path=prd_path,
            file_blueprint_path=bp_path,
        )

        assert result.verdict == "PASS"
        assert len(result.stages) == 3
        for stage in result.stages:
            assert stage["status"] == "complete"

    def test_trackers_written_for_each_stage(self, ps, tmp_path):
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        state_dir = tmp_path / "pipeline_state"
        prd_path = tmp_path / "prd.json"
        prd_path.write_text("{}")
        bp_path = tmp_path / "file_blueprint.json"
        bp_path.write_text("[]")

        stages = [
            ps.PipelineStage(name="implement", brief_template="Implement", gate_function=_always_pass_gate),
            ps.PipelineStage(name="polish", brief_template="Polish", gate_function=_always_pass_gate),
        ]

        ps.run_pipeline(stages, project_dir=project_dir, pipeline_state_dir=state_dir, prd_path=prd_path, file_blueprint_path=bp_path)

        assert (state_dir / "implement_tracker.json").exists()
        assert (state_dir / "polish_tracker.json").exists()
        tracker = json.loads((state_dir / "implement_tracker.json").read_text())
        assert tracker["status"] == "complete"
        assert tracker["attempts"] == 1


class TestPipelineGateRetry:
    def test_gate_fails_then_passes_on_retry(self, ps, tmp_path):
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        state_dir = tmp_path / "pipeline_state"
        prd_path = tmp_path / "prd.json"
        prd_path.write_text("{}")
        bp_path = tmp_path / "file_blueprint.json"
        bp_path.write_text("[]")

        stages = [
            ps.PipelineStage(name="stage_2", brief_template="Stage 2", gate_function=_fail_then_pass_gate, max_retries=3),
        ]

        result = ps.run_pipeline(stages, project_dir=project_dir, pipeline_state_dir=state_dir, prd_path=prd_path, file_blueprint_path=bp_path)

        assert result.verdict == "PASS"
        assert result.stages[0]["attempts"] == 2
        assert len(result.stages[0]["gate_results"]) == 2
        assert result.stages[0]["gate_results"][0]["passed"] is False
        assert result.stages[0]["gate_results"][1]["passed"] is True


class TestPipelineGateBlock:
    def test_consecutive_failures_return_block(self, ps, tmp_path):
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        state_dir = tmp_path / "pipeline_state"
        prd_path = tmp_path / "prd.json"
        prd_path.write_text("{}")
        bp_path = tmp_path / "file_blueprint.json"
        bp_path.write_text("[]")

        stages = [
            ps.PipelineStage(name="implement", brief_template="Implement", gate_function=_always_pass_gate),
            ps.PipelineStage(name="compile", brief_template="Compile", gate_function=_always_fail_gate, max_retries=3),
        ]

        result = ps.run_pipeline(stages, project_dir=project_dir, pipeline_state_dir=state_dir, prd_path=prd_path, file_blueprint_path=bp_path)

        assert result.verdict == "BLOCK"
        assert result.failed_stage == "compile"
        assert "flutter analyze" in result.failure_reason
        assert result.stages[0]["status"] == "complete"
        assert result.stages[1]["status"] == "failed"
        assert result.stages[1]["attempts"] == 3


class TestPipelineBriefRendering:
    def test_brief_template_variables_substituted(self, ps, tmp_path):
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        state_dir = tmp_path / "pipeline_state"
        prd_path = tmp_path / "prd.json"
        prd_path.write_text("{}")
        bp_path = tmp_path / "file_blueprint.json"
        bp_path.write_text("[]")

        template = "PRD at {prd_path}\nBlueprint at {file_blueprint_path}\nProject at {project_dir}"
        stages = [
            ps.PipelineStage(name="test_brief", brief_template=template, gate_function=_always_pass_gate),
        ]

        ps.run_pipeline(stages, project_dir=project_dir, pipeline_state_dir=state_dir, prd_path=prd_path, file_blueprint_path=bp_path)

        brief = (state_dir / "test_brief_brief.md").read_text()
        assert str(prd_path) in brief
        assert str(bp_path) in brief
        assert str(project_dir) in brief


# ---------------------------------------------------------------------------
# Stage 2 Brief Generation Tests (U3)
# ---------------------------------------------------------------------------

def _sample_prd():
    return {
        "app_name": "Task Manager",
        "pages": [
            {"id": "home", "title": "Home"},
            {"id": "detail", "title": "Task Detail"},
            {"id": "settings", "title": "Settings"},
        ],
        "file_count": 8,
    }


def _sample_file_blueprint():
    return [
        {"path": "lib/main.dart", "role": "app_entry", "description": "App bootstrap"},
        {"path": "lib/screens/home_screen.dart", "role": "screen", "description": "Home page"},
        {"path": "lib/screens/detail_screen.dart", "role": "screen", "description": "Detail view"},
        {"path": "lib/screens/settings_screen.dart", "role": "screen", "description": "Settings"},
        {"path": "lib/models/task.dart", "role": "model", "description": "Task data model"},
        {"path": "lib/services/task_service.dart", "role": "service", "description": "Task CRUD"},
    ]


def _sample_page_data_matrix():
    return [
        {"page": "home", "data_sources": ["task_service.getAllTasks()", "settings.theme"]},
        {"page": "detail", "data_sources": ["task_service.getTask(id)"]},
        {"page": "settings", "data_sources": ["shared_preferences"]},
    ]


class TestStage2BriefGeneration:
    def test_brief_contains_all_planned_files(self, ps):
        prd = _sample_prd()
        blueprint = _sample_file_blueprint()
        matrix = _sample_page_data_matrix()

        brief = ps.generate_stage2_brief(prd, blueprint, matrix)

        for entry in blueprint:
            assert entry["path"] in brief

        assert "## PRD Overview" in brief
        assert "## File Blueprint" in brief
        assert "## Acceptance Criteria" in brief
        assert "Task Manager" in brief

    def test_brief_contains_anti_pattern_list(self, ps):
        brief = ps.generate_stage2_brief(_sample_prd(), _sample_file_blueprint(), _sample_page_data_matrix())

        assert "## Anti-Pattern Prohibition List" in brief
        assert "onPressed" in brief
        assert "TODO" in brief
        assert "FIXME" in brief
        assert "debugPrint" in brief

    def test_large_prd_uses_file_path_reference(self, ps):
        large_pages = [{"id": "page_{}".format(i), "title": "Page {}".format(i), "purpose": "x" * 200} for i in range(500)]
        prd = {"app_name": "Big App", "pages": large_pages, "file_count": 600, "prd_file_path": "/tmp/prd.json"}

        brief = ps.generate_stage2_brief(prd, _sample_file_blueprint(), [])

        assert "```json" not in brief
        assert "too large to inline" in brief
        assert "/tmp/prd.json" in brief

    def test_empty_page_data_matrix(self, ps):
        brief = ps.generate_stage2_brief(_sample_prd(), _sample_file_blueprint(), [])

        assert "No page-data mappings defined" in brief

    def test_acceptance_criteria_lists_all_files(self, ps):
        blueprint = _sample_file_blueprint()
        brief = ps.generate_stage2_brief(_sample_prd(), blueprint, [])

        for entry in blueprint:
            assert "- [ ] `{}`".format(entry["path"]) in brief

