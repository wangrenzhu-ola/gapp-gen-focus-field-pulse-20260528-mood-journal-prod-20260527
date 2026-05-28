# CEO/PMO Next-Round Decision Brief

## Scope

This brief summarizes team evidence from Epic #132 Stories #137-#141. It does not replace Engineering, QA, Security, PR, or Kanban acceptance. It is a decision artifact for the next round after the current Story #141 closeout evidence is validated and backwritten.

## Evidence Read

- Story #137 closed after PR #13 merged. The final evidence says generated widget tests now assert AppSpec-specific UI, review assets became template-aware, local validation passed, and prior black-box acceptance remained valid.
- Story #138 closed after PR #14 merged. The closeout evidence says review asset metadata, material-pack precheck, and consistency-risk outputs were committed, and fresh-main compiler, review-assets, gapp, and black-box smoke passed.
- Story #139 closed through manual QA recovery against the real implementation checkout. The evidence records two Android black-box acceptance passes and no product P0/P1 bug.
- Story #140 closed after PR #15 merged. The evidence records the configurable security gate, post-merge safety/review/gapp/black-box validation, a fix for disabled security review overblocking, and a stale emulator package cleanup before device pass.
- Story #141 earlier GCW handoffs correctly identified that candidate/CEO artifacts existed only as phase synthesis and that final acceptance needed repo-local artifacts plus GitHub/Kanban backwrite.

## Decision

Before expanding the organization to more parallel delivery capacity, harden GCW closeout semantics and evidence gates.

The next round should prioritize:

1. semantic handoff gating, so blocked handoffs stop auto-continue even when a downstream worker can start;
2. evidence backwrite completeness, so GitHub Issue, Hermes Kanban, PR, merge, and run handoff agree before closeout;
3. stale runtime artifact controls, so black-box acceptance is tied to fresh install/build evidence;
4. precise security gate behavior, so disabled full audit still preserves red lines without blocking ordinary medium-risk intents;
5. repo-checkout enforcement for implementation phases, so durable artifacts are written to the target repository rather than only to GCW phase workdirs.

## Candidate To Promote

Promote `gcw_semantic_handoff_gate.v1` as a schema candidate. The candidate should require each phase handoff to state:

- semantic verdict and blocked status;
- runtime execution verdict and reason;
- whether auto-continue must stop;
- available and missing evidence;
- next allowed phases;
- required GitHub, Kanban, repo artifact, report, and handoff backwrite targets.

## Non-Claims

- This brief does not claim Epic #132 completion.
- This brief does not claim Story #141 acceptance until the PR, validation, merge or pending-PR status, GitHub issue comment, Kanban comment, report, and handoff JSON are all read back.
- This brief does not write one-off progress to memory.

## PMO Recommendation

Use the Story #141 recovery package as the closeout template for future GCW governance stories: repo-local artifact package first, focused validation second, evidence backwrite third, merge/readback last.
