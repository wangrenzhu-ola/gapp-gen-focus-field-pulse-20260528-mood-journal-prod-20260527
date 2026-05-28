# Issue 139 Closeout Summary

```yaml
issue_id: "139"
story_count: 0
fix_loop_count: 0
final_verdict: PASS-INFRASTRUCTURE
primary_pr_url: "<filled at PR open; link the `feat/issue-139-omx-pipeline` PR>"
```

> `final_verdict: PASS-INFRASTRUCTURE` is intentional. Issue 139 is the refactor
> that **enables** the OMX pipeline; it is not itself a multi-Story shipping
> exercise. The "3 issues + ≥1 fix-loop" closeout evidence (origin R7) is
> produced by the **first three product issues** that ship through this
> pipeline using the runbook below; those summaries land alongside this file
> as `docs/closeout/issue-<N>-summary.md`.

## Why this issue closes without OMX runs

- Plan: [`docs/plans/2026-05-26-001-refactor-gapp-omx-pipeline-handoff-plan.md`](../plans/2026-05-26-001-refactor-gapp-omx-pipeline-handoff-plan.md) (`status: completed` after this PR merges).
- Runbook: [`docs/runbooks/issue-139-omx-pipeline.md`](../runbooks/issue-139-omx-pipeline.md).
- Implementation Units U1–U5 in this PR; U6 (deletion of dead `route_goal_mode` / `find_goal_mode_runtime` / `goal_mode_runtime.py`) intentionally deferred per plan §Deferred to Follow-Up Work.

## Refusal / embedded-lane evidence (origin R7)

After the embedded-lane fix, standard legacy /gapp App Factory dispatch surfaces
still refuse, but production package/mobile-screenshot intents are handled by
gapp-owned orchestration instead of raw manual OMX instructions:

```bash
$ bin/gapp goal "make a pomodoro app"
gapp: gapp legacy App Factory routing is disabled for standard requests. Production package/mobile-screenshot intents are handled by the embedded gapp-owned OMX production lane; use `gapp generate <intent>` for that path. Read-only handoff commands remain available: gapp brief <appspec>; gapp feature-inventory <appspec>. See docs/runbooks/issue-139-omx-pipeline.md.

$ bin/gapp goal "请产包并发手机端截图" --output-dir /tmp/gapp-goal-prod --json
# writes gapp_manifest.json + omx/run.json + omx/ledger.jsonl + package_quality_verdict.json
# returns BLOCK until OMX Story/team/UltraQA/package/screenshot evidence is complete.
```

Verified by `tests/test_gapp_app_factory_refuse.py` and `tests/test_gapp_embedded_omx_production_lane.py`.

The dead helpers (`route_goal_mode`, `find_goal_mode_runtime`,
`run_goal_runtime`, `goal_mode_runtime.py`, `gapp_gcw_worker.py`,
`gapp_queue.py`) remain in the tree as reachable-only-from-tests stubs until
U6 removes them in a follow-up PR. Grep evidence:

```text
$ git grep -nE 'route_goal_mode|find_goal_mode_runtime' \
    -- ':!docs/architecture/' ':!tests/' ':!test_output/'
skills/flutter-app-generator/gapp.py:    def find_goal_mode_runtime
skills/flutter-app-generator/gapp.py:    def route_goal_mode
# ↑ definitions only; no caller wires the parser to them after U3.
```

The argparse `goal` / `route` / `queue …` / `board` handlers all point at
`refuse_legacy_app_factory` (see `tests/test_gapp_app_factory_refuse.py::test_route_goal_mode_still_raises_when_called_directly`).

## Pending closeout work (tracked, not blocking PR merge)

- [ ] First product issue shipped via OMX pipeline → `docs/closeout/issue-<N1>-summary.md`.
- [ ] Second product issue shipped → `docs/closeout/issue-<N2>-summary.md`.
- [ ] Third product issue shipped, ≥ 1 of the three with `fix_loop_count >= 1` → `docs/closeout/issue-<N3>-summary.md`.
- [ ] U6 follow-up PR removes dead `route_goal_mode` / `find_goal_mode_runtime` / `goal_mode_runtime.py` / `gapp_gcw_worker.py` / `gapp_queue.py`.
