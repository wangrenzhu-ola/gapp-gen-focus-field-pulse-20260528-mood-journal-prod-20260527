#!/usr/bin/env python3
"""Failure-path coverage for the ``package_builder_lane`` gate (PR #127).

The migration shim added in PR #127 lets legacy v1 jobs progress without a
dedicated ``package_builder_lane`` evidence file, but **new v2+ jobs must
still be blocked** when the gate's evidence is not ``pass``. This test
constructs a v2 job whose worker readback advertises evidence for every
required gate, but where the ``package_builder_lane`` evidence file carries
``status='blocked'`` / ``verdict='blocked'``. The test asserts that
``_worker_completion_blocker`` rejects the readback with a blocker message
that names the offending gate.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_QUEUE_PATH = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp_queue.py"


def _load_gapp_queue():
    spec = importlib.util.spec_from_file_location("gapp_queue_for_pbl_blocker", GAPP_QUEUE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gapp_queue = _load_gapp_queue()


def _write_pass_evidence(path: Path, *, job_id: str, goal_id: str, story_count: int, story_ids: list[str] | None = None) -> None:
    payload = {
        "status": "pass",
        "verdict": "pass",
        "job_id": job_id,
        "goal_id": goal_id,
        "story_count": story_count,
    }
    if story_ids is not None:
        payload["story_prs"] = [
            {
                "story_id": story_id,
                "pr_url": f"https://github.com/wangrenzhu-ola/automated-flutter-app-generator/pull/{1000 + index}",
                "pr_status": "merged",
            }
            for index, story_id in enumerate(story_ids, start=1)
        ]
    path.write_text(json.dumps(payload), encoding="utf-8")


def _write_blocked_evidence(path: Path, *, job_id: str, goal_id: str, story_count: int) -> None:
    path.write_text(
        json.dumps(
            {
                "status": "blocked",
                "verdict": "blocked",
                "job_id": job_id,
                "goal_id": goal_id,
                "story_count": story_count,
            }
        ),
        encoding="utf-8",
    )


def test_worker_completion_blocker_flags_blocked_package_builder_lane_for_v2_job(tmp_path: Path):
    """A v2 job whose package_builder_lane evidence is ``blocked`` must be rejected.

    All other required worker-evidence gates pass; only the
    ``package_builder_lane`` evidence file is blocked. The blocker string
    returned by ``_worker_completion_blocker`` MUST mention
    ``package_builder_lane`` so operators can see which gate failed.
    """

    queue_root = tmp_path / "queue"
    job_id = "job-pbl-blocked-001"
    goal_id = "goal-pbl-blocked-001"

    job_root = gapp_queue.job_dir(queue_root, job_id)
    evidence_dir = job_root / "worker_completion_evidence"
    evidence_dir.mkdir(parents=True)

    # Synthesize 3 story execution evidence refs so the readback's
    # story_count == 3 lineage check passes.
    story_refs = []
    story_ids = []
    for index in range(3):
        story_ref = job_root / f"story_{index}.json"
        story_id = f"S{index}"
        story_ref.write_text(
            json.dumps({"story_id": story_id, "verdict": "pass"}),
            encoding="utf-8",
        )
        story_refs.append(str(story_ref))
        story_ids.append(story_id)
    story_count = len(story_refs)

    # Write passing evidence for every required gate EXCEPT
    # ``package_builder_lane`` which we explicitly mark as blocked.
    pass_keys = [
        key for key in gapp_queue.REQUIRED_WORKER_EVIDENCE if key != "package_builder_lane"
    ]
    evidence_refs: dict[str, str] = {}
    for key in pass_keys:
        path = evidence_dir / f"{key}.json"
        _write_pass_evidence(path, job_id=job_id, goal_id=goal_id, story_count=story_count, story_ids=story_ids if key == "story_source_pr" else None)
        evidence_refs[key] = str(path)

    package_builder_lane_path = evidence_dir / "package_builder_lane.json"
    _write_blocked_evidence(
        package_builder_lane_path,
        job_id=job_id,
        goal_id=goal_id,
        story_count=story_count,
    )
    evidence_refs["package_builder_lane"] = str(package_builder_lane_path)

    job = {
        "schema_version": gapp_queue.CURRENT_JOB_SCHEMA_VERSION,
        "job_id": job_id,
        "goal_id": goal_id,
        "goal_lane": {
            "story_execution_evidence_refs": story_refs,
        },
        "artifact_refs": {},
    }

    readback_ref = job_root / "worker_readback.json"
    readback_payload = {
        "status": "pass",
        "job_id": job_id,
        "goal_id": goal_id,
        "story_count": story_count,
        "evidence_refs": evidence_refs,
    }
    readback_ref.write_text(json.dumps(readback_payload), encoding="utf-8")

    # Sanity: the migration shim must NOT classify this job as legacy.
    assert gapp_queue._is_legacy_job(job) is False

    blocker, normalized = gapp_queue._worker_completion_blocker(
        queue_root, job, readback_payload, readback_ref
    )

    assert blocker is not None, (blocker, normalized)
    assert "package_builder_lane" in blocker, blocker
    assert "not pass" in blocker, blocker
    # Earlier gates were normalized successfully; package_builder_lane was not.
    assert "package_builder_lane" not in normalized, normalized


def test_worker_completion_blocker_passes_when_package_builder_lane_evidence_passes(tmp_path: Path):
    """Sanity counter-test: identical job with ``pass`` evidence must succeed.

    Guards the negative test above against false positives caused by an
    unrelated misconfiguration (e.g., wrong story_count or missing ref).
    """

    queue_root = tmp_path / "queue"
    job_id = "job-pbl-pass-001"
    goal_id = "goal-pbl-pass-001"

    job_root = gapp_queue.job_dir(queue_root, job_id)
    evidence_dir = job_root / "worker_completion_evidence"
    evidence_dir.mkdir(parents=True)

    story_refs = []
    story_ids = []
    for index in range(3):
        story_ref = job_root / f"story_{index}.json"
        story_id = f"S{index}"
        story_ref.write_text(
            json.dumps({"story_id": story_id, "verdict": "pass"}),
            encoding="utf-8",
        )
        story_refs.append(str(story_ref))
        story_ids.append(story_id)
    story_count = len(story_refs)

    evidence_refs: dict[str, str] = {}
    for key in gapp_queue.REQUIRED_WORKER_EVIDENCE:
        path = evidence_dir / f"{key}.json"
        _write_pass_evidence(path, job_id=job_id, goal_id=goal_id, story_count=story_count, story_ids=story_ids if key == "story_source_pr" else None)
        evidence_refs[key] = str(path)

    job = {
        "schema_version": gapp_queue.CURRENT_JOB_SCHEMA_VERSION,
        "job_id": job_id,
        "goal_id": goal_id,
        "goal_lane": {
            "story_execution_evidence_refs": story_refs,
        },
        "artifact_refs": {},
    }

    readback_ref = job_root / "worker_readback.json"
    readback_payload = {
        "status": "pass",
        "job_id": job_id,
        "goal_id": goal_id,
        "story_count": story_count,
        "evidence_refs": evidence_refs,
    }
    readback_ref.write_text(json.dumps(readback_payload), encoding="utf-8")

    blocker, normalized = gapp_queue._worker_completion_blocker(
        queue_root, job, readback_payload, readback_ref
    )

    assert blocker is None, (blocker, normalized)
    assert "package_builder_lane" in normalized, normalized
