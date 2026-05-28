"""Pipeline Stages — multi-stage execution engine with gate verification.

Orchestrates sequential stage execution, each dispatched via `omx team` with
independent gate validation. Follows _monitor_omx_team() poll + timeout pattern.
"""

import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


@dataclass
class GateResult:
    passed: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    evidence: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PipelineStage:
    name: str
    brief_template: str
    gate_function: Callable[[Path, Dict[str, Any]], "GateResult"]
    max_retries: int = 3
    worker_count: int = 3
    description: str = ""


@dataclass
class StageTracker:
    stage_name: str
    status: str = "pending"
    attempts: int = 0
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    gate_results: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage_name": self.stage_name,
            "status": self.status,
            "attempts": self.attempts,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "gate_results": self.gate_results,
            "error": self.error,
        }


@dataclass
class PipelineResult:
    verdict: str
    stages: List[Dict[str, Any]] = field(default_factory=list)
    failed_stage: Optional[str] = None
    failure_reason: Optional[str] = None
    elapsed_seconds: float = 0.0


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_tracker(tracker: StageTracker, pipeline_state_dir: Path) -> None:
    path = pipeline_state_dir / f"{tracker.stage_name}_tracker.json"
    path.write_text(json.dumps(tracker.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _render_stage_brief(
    stage: PipelineStage,
    *,
    prd_path: Path,
    file_blueprint_path: Path,
    project_dir: Path,
    pipeline_state_dir: Path,
    extra_context: Optional[Dict[str, Any]] = None,
) -> str:
    brief = stage.brief_template
    brief = brief.replace("{prd_path}", str(prd_path))
    brief = brief.replace("{file_blueprint_path}", str(file_blueprint_path))
    brief = brief.replace("{project_dir}", str(project_dir))
    brief = brief.replace("{pipeline_state_dir}", str(pipeline_state_dir))
    if extra_context:
        for key, value in extra_context.items():
            brief = brief.replace(f"{{{key}}}", str(value))
    return brief


def _dispatch_stage(
    stage: PipelineStage,
    *,
    omx_bin: str,
    team_name: str,
    brief_path: Path,
) -> Dict[str, Any]:
    cmd = [
        omx_bin, "team", f"{stage.worker_count}:executor",
        f"Execute stage '{stage.name}' following the brief at {brief_path}.",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return {
            "dispatched": result.returncode == 0,
            "exit_code": result.returncode,
            "stdout_tail": result.stdout[-500:] if result.stdout else "",
            "stderr_tail": result.stderr[-500:] if result.stderr else "",
        }
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as exc:
        return {"dispatched": False, "exit_code": -1, "error": str(exc)}


def _monitor_stage(
    *,
    omx_bin: str,
    team_name: str,
    timeout_seconds: int = 1200,
    poll_interval: int = 30,
) -> Dict[str, Any]:
    start = time.time()
    while (time.time() - start) < timeout_seconds:
        time.sleep(poll_interval)
        try:
            status_result = subprocess.run(
                [omx_bin, "team", "status", team_name, "--json"],
                capture_output=True, text=True, timeout=30,
            )
        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            continue

        if status_result.returncode != 0:
            continue

        try:
            status = json.loads(status_result.stdout)
        except (json.JSONDecodeError, ValueError):
            continue

        tasks = status.get("tasks", {})
        if tasks.get("completed", 0) == tasks.get("total", 0) and tasks.get("total", 0) > 0:
            return {"completed": True, "timed_out": False, "elapsed": round(time.time() - start, 1)}

    return {"completed": False, "timed_out": True, "elapsed": round(time.time() - start, 1)}


def run_pipeline(
    stages: List[PipelineStage],
    *,
    project_dir: Path,
    pipeline_state_dir: Path,
    prd_path: Path,
    file_blueprint_path: Path,
    omx_bin: Optional[str] = None,
    stage_timeout: int = 1200,
    poll_interval: int = 30,
    extra_context: Optional[Dict[str, Any]] = None,
    gate_context: Optional[Dict[str, Any]] = None,
) -> PipelineResult:
    """Execute pipeline stages sequentially with gate verification.

    Each stage is dispatched via omx team, monitored for completion,
    then validated by its gate_function. Failed gates trigger retry
    up to max_retries per stage.

    If omx_bin is None, stages run in "dry" mode: brief is written,
    gate is evaluated immediately (useful when worker runs externally).
    """
    pipeline_state_dir.mkdir(parents=True, exist_ok=True)
    start = time.time()
    completed_stages = []  # type: List[Dict[str, Any]]

    for stage in stages:
        tracker = StageTracker(stage_name=stage.name)
        tracker.started_at = _now()
        tracker.status = "running"
        _write_tracker(tracker, pipeline_state_dir)

        gate_passed = False
        last_gate = None  # type: Optional[GateResult]

        for attempt in range(1, stage.max_retries + 1):
            tracker.attempts = attempt

            brief_content = _render_stage_brief(
                stage,
                prd_path=prd_path,
                file_blueprint_path=file_blueprint_path,
                project_dir=project_dir,
                pipeline_state_dir=pipeline_state_dir,
                extra_context=extra_context,
            )
            brief_path = pipeline_state_dir / f"{stage.name}_brief.md"
            brief_path.write_text(brief_content, encoding="utf-8")

            if omx_bin:
                team_name = f"pipeline-{stage.name}-{attempt}"
                dispatch = _dispatch_stage(stage, omx_bin=omx_bin, team_name=team_name, brief_path=brief_path)
                if dispatch.get("dispatched"):
                    _monitor_stage(
                        omx_bin=omx_bin,
                        team_name=team_name,
                        timeout_seconds=stage_timeout,
                        poll_interval=poll_interval,
                    )

            last_gate = stage.gate_function(project_dir, gate_context or {})
            tracker.gate_results.append({
                "attempt": attempt,
                "passed": last_gate.passed,
                "errors": last_gate.errors,
                "warnings": last_gate.warnings,
                "timestamp": _now(),
            })
            _write_tracker(tracker, pipeline_state_dir)

            if last_gate.passed:
                gate_passed = True
                break

        if gate_passed:
            tracker.status = "complete"
            tracker.completed_at = _now()
        else:
            tracker.status = "failed"
            tracker.completed_at = _now()
            tracker.error = "; ".join(last_gate.errors) if last_gate else "Unknown gate failure"

        _write_tracker(tracker, pipeline_state_dir)
        completed_stages.append(tracker.to_dict())

        if not gate_passed:
            return PipelineResult(
                verdict="BLOCK",
                stages=completed_stages,
                failed_stage=stage.name,
                failure_reason=tracker.error,
                elapsed_seconds=round(time.time() - start, 1),
            )

    return PipelineResult(
        verdict="PASS",
        stages=completed_stages,
        elapsed_seconds=round(time.time() - start, 1),
    )


# ---------------------------------------------------------------------------
# Stage 2 Brief Generation
# ---------------------------------------------------------------------------

_PRD_INLINE_LINE_LIMIT = 2000

STAGE2_ANTI_PATTERNS = [
    "No empty `onPressed: () {}`",
    "No `// TODO` or `// FIXME`",
    "No `Center(child: Text(` empty states",
    "No `print(` debug statements (use debugPrint)",
    "No mock/placeholder data",
]


def _group_files_by_role(file_blueprint):
    # type: (List[Dict]) -> Dict[str, List[Dict]]
    groups = {}  # type: Dict[str, List[Dict]]
    for entry in file_blueprint:
        role = entry.get("role", "other")
        groups.setdefault(role, []).append(entry)
    return groups


def _render_prd_section(prd):
    # type: (Dict) -> str
    prd_json = json.dumps(prd, indent=2, ensure_ascii=False)
    prd_lines = prd_json.splitlines()

    app_name = prd.get("app_name", prd.get("name", "Unknown App"))
    pages = prd.get("pages", [])
    page_count = len(pages)
    file_count = prd.get("file_count", 0)

    lines = []  # type: List[str]
    lines.append("## PRD Overview")
    lines.append("")
    lines.append("- **App name:** {}".format(app_name))
    lines.append("- **Page count:** {}".format(page_count))
    lines.append("- **File count:** {}".format(file_count))
    lines.append("")

    if len(prd_lines) > _PRD_INLINE_LINE_LIMIT:
        prd_path = prd.get("prd_file_path", "prd.json")
        lines.append("PRD is too large to inline ({} lines).".format(len(prd_lines)))
        lines.append("Refer to file: `{}`".format(prd_path))
    else:
        lines.append("### Full PRD")
        lines.append("")
        lines.append("```json")
        lines.append(prd_json)
        lines.append("```")

    return "\n".join(lines)


def _render_file_blueprint_section(file_blueprint):
    # type: (List[Dict]) -> str
    lines = []  # type: List[str]
    lines.append("## File Blueprint")
    lines.append("")

    grouped = _group_files_by_role(file_blueprint)
    role_order = ["app_entry", "app_shell", "routing", "theme", "screen", "widgets", "model", "service", "utility"]
    rendered_roles = set()  # type: set

    for role in role_order:
        if role in grouped:
            rendered_roles.add(role)
            lines.append("### {}".format(role))
            lines.append("")
            for entry in grouped[role]:
                path = entry.get("path", "unknown")
                desc = entry.get("description", "")
                if desc:
                    lines.append("- `{}` \u2014 {}".format(path, desc))
                else:
                    lines.append("- `{}`".format(path))
            lines.append("")

    for role, entries in sorted(grouped.items()):
        if role not in rendered_roles:
            lines.append("### {}".format(role))
            lines.append("")
            for entry in entries:
                path = entry.get("path", "unknown")
                desc = entry.get("description", "")
                if desc:
                    lines.append("- `{}` \u2014 {}".format(path, desc))
                else:
                    lines.append("- `{}`".format(path))
            lines.append("")

    return "\n".join(lines)


def _render_page_data_matrix_section(page_data_matrix):
    # type: (List[Dict]) -> str
    lines = []  # type: List[str]
    lines.append("## Page-Data Matrix")
    lines.append("")

    if not page_data_matrix:
        lines.append("_No page-data mappings defined._")
        return "\n".join(lines)

    lines.append("| Page | Data Sources |")
    lines.append("|------|--------------|")
    for entry in page_data_matrix:
        page = entry.get("page_id", entry.get("page", "unknown"))
        data_sources = entry.get("data_sources", entry.get("reads_entities", []))
        if isinstance(data_sources, list):
            sources_str = ", ".join(str(s) for s in data_sources)
        else:
            sources_str = str(data_sources)
        lines.append("| {} | {} |".format(page, sources_str))

    return "\n".join(lines)


def generate_stage2_brief(prd, file_blueprint, page_data_matrix):
    # type: (Dict, List[Dict], List[Dict]) -> str
    """Generate the Stage 2 (code implementation) worker brief.

    Produces a markdown brief containing the PRD overview, file blueprint,
    page-data matrix, implementation instructions, anti-pattern prohibitions,
    and acceptance criteria for downstream code-generation workers.
    """
    sections = []  # type: List[str]

    sections.append("# Stage 2: Code Implementation Brief")
    sections.append("")
    sections.append(_render_prd_section(prd))
    sections.append("")
    sections.append(_render_file_blueprint_section(file_blueprint))
    sections.append("")
    sections.append(_render_page_data_matrix_section(page_data_matrix))
    sections.append("")

    # Implementation instructions
    sections.append("## Implementation Instructions")
    sections.append("")
    sections.append("1. Implement each file listed in the file blueprint above.")
    sections.append("2. Every file must contain complete, working business logic.")
    sections.append("3. Use the page-data matrix to wire data sources to each screen.")
    sections.append("4. Follow Flutter/Dart best practices and maintain consistent code style.")
    sections.append("5. All navigation routes must be connected and functional.")
    sections.append("")

    # Anti-pattern prohibition
    sections.append("## Anti-Pattern Prohibition List")
    sections.append("")
    sections.append("The following patterns are **strictly forbidden** in generated code:")
    sections.append("")
    for pattern in STAGE2_ANTI_PATTERNS:
        sections.append("- {}".format(pattern))
    sections.append("")

    # Acceptance criteria
    sections.append("## Acceptance Criteria")
    sections.append("")
    sections.append("- All blueprint files must exist with real logic (no stubs).")
    sections.append("- Every screen must render meaningful content and handle user interaction.")
    sections.append("- All data models must include proper serialization.")
    sections.append("- All services must implement actual API calls or data operations.")
    sections.append("")
    sections.append("### Required Files")
    sections.append("")
    for entry in file_blueprint:
        path = entry.get("path", "unknown")
        sections.append("- [ ] `{}`".format(path))

    return "\n".join(sections)


# ---------------------------------------------------------------------------
# Stage 3 Brief Generation (Design Polish)
# ---------------------------------------------------------------------------

def generate_stage3_brief(design_spec, page_data_matrix, style_guide=None):
    # type: (Dict, List[Dict], Optional[Dict]) -> str
    """Generate the Stage 3 (design polish) worker brief.

    Instructs workers to add CustomPainter backgrounds, animations,
    themed navigation, and replace plain backgrounds.
    """
    sections = []  # type: List[str]

    sections.append("# Stage 3: Design Polish Brief")
    sections.append("")

    # Design system section
    sections.append("## Design System Requirements")
    sections.append("")
    colors = design_spec.get("colors", {})
    if colors:
        sections.append("### Colors")
        sections.append("")
        for name, value in colors.items():
            sections.append("- **{}:** `{}`".format(name, value))
        sections.append("")

    typography = design_spec.get("typography", {})
    if typography:
        sections.append("### Typography")
        sections.append("")
        for name, value in typography.items():
            sections.append("- **{}:** {}".format(name, value))
        sections.append("")

    sections.append("### Animation")
    sections.append("")
    sections.append("- Entry animation: 200-400ms page transition using AnimationController")
    sections.append("- Duration: {}ms default".format(design_spec.get("animation_duration_ms", 300)))
    sections.append("")

    # Mandatory actions
    sections.append("## Mandatory Actions")
    sections.append("")
    sections.append("1. **CustomPainter background:** Every page screen must have a CustomPainter or CustomPaint layer for background decoration")
    sections.append("2. **Replace plain backgrounds:** Remove all `Colors.white` or `Colors.grey` scaffold backgrounds — use themed gradients or layered backgrounds")
    sections.append("3. **Entry animations:** Add AnimationController-based page transition (200-400ms)")
    sections.append("4. **Custom NavigationBar:** Replace default BottomNavigationBar with a themed custom implementation")
    sections.append("5. **Consistent theming:** All colors must reference the design system palette above")
    sections.append("")

    # Pages to polish
    if page_data_matrix:
        sections.append("## Pages to Polish")
        sections.append("")
        for entry in page_data_matrix:
            page_id = entry.get("page_id", entry.get("page", "unknown"))
            must_show = entry.get("must_show", [])
            if must_show:
                sections.append("- **{}**: must_show = {}".format(page_id, ", ".join(str(m) for m in must_show)))
            else:
                sections.append("- **{}**".format(page_id))
        sections.append("")

    # Gate criteria
    sections.append("## Gate Criteria")
    sections.append("")
    sections.append("- Every page file contains `CustomPainter(` or `CustomPaint(`")
    sections.append("- No `backgroundColor: Colors.white` anywhere in lib/")
    sections.append("- At least one `AnimationController` instance in the project")
    sections.append("- Custom NavigationBar widget (not `BottomNavigationBar(` default)")

    return "\n".join(sections)
