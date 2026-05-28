#!/usr/bin/env python3
"""Issue #99 regression test — superseded by issue 139.

The original default `/gapp <intent>` Story-PR lane this file used to verify
(implicit natural-language routing → goal mode → per-Story PR dispatch) is
hard-disabled by issue 139 U3. The implicit route no longer rewrites unknown
first arguments to `goal`; multi-Story PR-per-Story orchestration moves to
the OMX pipeline. See `docs/runbooks/issue-139-omx-pipeline.md`.

This file now verifies the post-U3 contract: the implicit route fails
cleanly via argparse instead of silently materializing package-pool state.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
GAPP_BIN = REPO_ROOT / "bin" / "gapp"


def test_implicit_natural_language_no_longer_routes(tmp_path: Path) -> None:
    pool = tmp_path / "package-pool"
    env = os.environ.copy()
    env["GAPP_SKIP_MOBILE_BUILDS"] = "1"
    result = subprocess.run(
        [
            str(GAPP_BIN),
            "a realistic field-service visit tracker with reminders",
            "--json",
            "--package-pool-root",
            str(pool),
            "--queue-root",
            str(tmp_path / "queue"),
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )
    assert result.returncode != 0, result.stdout
    combined = result.stdout + result.stderr
    assert "invalid choice" in combined or "unrecognized" in combined, combined
    assert not pool.exists() or not any(pool.iterdir())


if __name__ == "__main__":
    test_implicit_natural_language_no_longer_routes(Path("/tmp/issue99-refuse-1"))
    print("PASS: legacy issue-99 implicit /gapp routing surfaces argparse error post-issue-139")
