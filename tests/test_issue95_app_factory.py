#!/usr/bin/env python3
"""Issue #95 regression test — superseded by issue 139.

The original Goal Mode App Factory orchestration contract this file used to
verify (`bin/gapp <intent>` → `route_goal_mode` → 10+ stories materialized
locally) is hard-disabled by issue 139 U3. Multi-Story dispatch now flows
through the OMX pipeline (`omx ralplan` → `omx ultragoal` → `omx team` →
`omx ultraqa`); see `docs/runbooks/issue-139-omx-pipeline.md`.

The legacy assertions are replaced with a single refusal contract: invoking
the legacy entry point must raise the OMX redirect message and not
materialize any package-pool state. The full deletion of the dead
`route_goal_mode` / `goal_mode_runtime.py` happens in U6.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_BIN = REPO_ROOT / "bin" / "gapp"

REDIRECT_TOKEN = "gapp App Factory legacy routing is disabled"


def test_legacy_goal_route_refuses_with_omx_redirect(tmp_path: Path) -> None:
    pool = tmp_path / "package-pool"
    env = os.environ.copy()
    env["GAPP_SKIP_MOBILE_BUILDS"] = "1"
    result = subprocess.run(
        [
            str(GAPP_BIN),
            "goal",
            "客户拜访记录和跟进提醒工具",
            "--json",
            "--package-pool-root",
            str(pool),
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )
    assert result.returncode != 0, result.stdout
    combined = result.stdout + result.stderr
    assert REDIRECT_TOKEN in combined, combined
    assert not pool.exists() or not any(pool.iterdir()), \
        "refusal must not materialize package-pool state"


if __name__ == "__main__":
    test_legacy_goal_route_refuses_with_omx_redirect(Path("/tmp/issue95-refuse-1"))
    print("PASS: legacy issue-95 Goal Mode App Factory contract refuses post-issue-139")
