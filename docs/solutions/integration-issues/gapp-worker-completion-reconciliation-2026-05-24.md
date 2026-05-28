# /gapp worker completion reconciliation closeout fact source

Date: 2026-05-24
Scope: Epic #103 / Story #104, 巨风灵光 production queue + worker completion lane.

## Problem

The `/gapp` production lane previously stopped at worker launch evidence. A job could show that a worker process was spawned, but the queue/board could not safely promote the job to `done` from durable Story evidence. This kept the system fail-closed, but left Epic #103 blocked on the final completion/readback gate.

## Implemented contract

`gapp queue sync-worker <job_id>` is now the authoritative reconciliation step from worker process output to production job state.

A worker-completed job can become `done` only when the worker readback verifies all required evidence:

1. `story_source_pr`
2. `source_repo_readback`
3. `feature_acceptance`
4. `black_box_evidence`

If any required evidence is missing, outside allowed roots, or not `pass`/`done`, `sync-worker` marks the job `blocked` and writes the blocker back to dispatch, gate evidence, board, and ledger.

## Safety rules

- `sync-worker` validates requested and persisted `job_id` as path-safe before deriving any job path.
- Worker readback and evidence refs are allowed only under the job root or package-pool root, except `story_source_pr`, which may be a GitHub PR URL.
- Existing deterministic queue jobs keep their legacy 5-gate progress denominator; worker-evidence jobs use the expanded completion gates.
- The bundled default worker remains fail-closed: it proves launch/readback only and does not claim Story completion.

## Verification

Merged PRs:

- #113 `Reconcile gapp worker completion evidence`

Validation commands:

- `pytest -q tests/test_issue104_worker_adapter.py tests/test_issue104_gapp_production_lane.py tests/test_issue108_single_chain.py tests/test_issue97_production_queue_board.py` → 34 passed.
- Active smoke with external worker command completed `dispatch_attempt`, `story_source_pr`, `source_repo_readback`, `feature_acceptance`, `black_box_evidence`, `story_readback`, and `done` gates to 100%.

## Operational use

1. Route a naked goal with a real worker command:
   `./bin/gapp "<app intent>" --json --executor-label <label> --worker-command "<argv>"`
2. Wait for worker exit.
3. Reconcile:
   `./bin/gapp queue sync-worker --queue-root <queue-root> <job-id>`
4. Trust only the board/ledger after sync. Do not close Story/Epic from launch evidence alone.
