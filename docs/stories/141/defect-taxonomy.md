# Defect Taxonomy From Stories #137-#141

This taxonomy is compact by design. It captures the repeatable failure modes that affected the AppSpec-to-A-package delivery chain and the GCW closeout flow.

| ID | Defect Class | Observed In | Symptom | Control To Add |
| --- | --- | --- | --- | --- |
| D1 | Default scaffold leakage | Story #137 | Generated widget test still asserted Flutter counter app behavior instead of the generated timer app. | Generated tests must assert app-specific UI markers and reject default scaffold markers. |
| D2 | Review-asset overclaim | Story #137, Story #138 | Screenshot briefs and compliance claims described UI or readiness not present in the actual app. | Review asset generation must be template-aware and mark missing legal/media/source evidence as blockers instead of fabricating readiness. |
| D3 | Runtime environment blocker | Stories #137-#140 | Flutter SDK/cache, PyYAML, debug keystore, simulator, or workspace problems blocked runtime validation. | Handoffs must distinguish product failures from environment blockers and require fresh rerun before closeout. |
| D4 | Stale runtime artifact | Story #139, Story #140 | Emulator/package state polluted black-box acceptance until stale package signature was removed. | Acceptance should uninstall or isolate package state and record APK SHA, package id, device id, and screenshot/log evidence. |
| D5 | Security-gate overblocking | Story #140 | Disabled full security review still blocked ordinary camera/location medium-risk intents as red-line violations. | Disabled audit mode must skip full review while preserving only absolute red lines and high-risk blocks. |
| D6 | Semantic handoff blocker ignored | Story #138, Story #140, Story #141 | GCW auto-continued after a handoff declared blocked or skipped acceptance. | Adopt `gcw_semantic_handoff_gate.v1`; blocked handoffs set `must_stop_auto_continue=true`. |
| D7 | Empty phase workdir mistaken for target checkout | Story #139, Story #141 | GCW phases ran in `work/` and could not validate source diffs or repo-local artifacts. | Implementation/recovery phases must verify `git status`, repo remote, branch, and expected artifact paths before claiming repo delivery. |
| D8 | Evidence backwrite gap | Stories #137-#141 | GitHub issue, Hermes Kanban, PR, and run artifacts did not always contain the same final evidence. | Closeout requires readback from every required evidence surface or a truthful blocker with exact CLI output. |
| D9 | Phase completion conflated with acceptance | Story #141 | Phase handoff existed, but durable candidate/CEO artifacts and final acceptance evidence were missing. | Closeout reports must separate phase verdict, artifact verdict, and acceptance verdict. |

## Prioritized Remediation

1. Implement the semantic handoff gate first because it prevents false downstream progress.
2. Enforce repo-checkout and artifact-path preflight for implementation phases.
3. Make GitHub Issue and Hermes Kanban backwrite/readback mandatory closeout targets.
4. Add runtime freshness controls to black-box acceptance.
5. Keep security red-line mode precise and test both enabled and disabled security-review paths.

## Stable Candidate

The stable I/O candidate from this taxonomy is `gcw_semantic_handoff_gate.v1`, represented in this package by `gcw_semantic_handoff_gate.schema.json`.
