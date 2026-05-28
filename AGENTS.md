# Team Worker Runtime Instructions

This file is generated for a live OMX team worker run and is disposable.

## Worker Identity
- Team: implement-the-flutter-2b2e5ed5
- Worker: worker-3
- Role: executor
- Leader cwd: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated
- Worktree root: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/.omx/team/implement-the-flutter-2b2e5ed5/worktrees/worker-3
- Team state root: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state
- Inbox path: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/workers/worker-3/inbox.md
- Mailbox path: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/mailbox/worker-3.json
- Leader mailbox path: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/mailbox/leader-fixed.json
- Task directory: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/tasks
- Worker status path: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/workers/worker-3/status.json
- Worker identity path: /Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/workers/worker-3/identity.json

## Protocol
1. Read your inbox at `/Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/workers/worker-3/inbox.md`.
2. Load the worker skill from the first existing path:
   - `${CODEX_HOME:-~/.codex}/skills/worker/SKILL.md`
   - `/Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.codex/skills/worker/SKILL.md`
   - `/Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/skills/worker/SKILL.md`
3. Send startup ACK before task work:

   `omx team api send-message --input "{"team_name":"implement-the-flutter-2b2e5ed5","from_worker":"worker-3","to_worker":"leader-fixed","body":"ACK: worker-3 initialized"}" --json`

4. Resolve canonical team state root in this order: `OMX_TEAM_STATE_ROOT` env -> worker identity `team_state_root` -> config/manifest `team_state_root` -> local cwd fallback.
5. Read task files from `/Users/wangrenzhu/work/AI-Infra/source-checkouts/automated-flutter-app-generator/outputs/mood-journal-prod/generated/.omx/state/team/implement-the-flutter-2b2e5ed5/tasks/task-<id>.json` using bare `task_id` values in APIs.
6. Use claim-safe lifecycle APIs only:
   - `omx team api claim-task --json`
   - `omx team api transition-task-status --json`
   - `omx team api release-task-claim --json` only for rollback to pending
7. Use mailbox delivery flow:
   - `omx team api mailbox-list --input "{"team_name":"implement-the-flutter-2b2e5ed5","worker":"worker-3"}" --json`
   - `omx team api mailbox-mark-delivered --input "{"team_name":"implement-the-flutter-2b2e5ed5","worker":"worker-3","message_id":"<MESSAGE_ID>"}" --json`
8. Preserve leader steering via inbox/mailbox nudges; task payload stays in inbox/task JSON, not this file.
9. Do not pass `workingDirectory` to legacy team_* MCP tools; use `omx team api` CLI interop.

## Message Protocol
- Always include `from_worker: "worker-3"`
- Send leader messages to `to_worker: "leader-fixed"`

## Scope Rules
- Follow task-specific edit scope from inbox/task JSON only.
- If blocked on a shared file, update status with a blocked reason and report upward.

<!-- OMX:TEAM:ROLE:START -->
<team_worker_role>
You are operating as the **executor** role for this team run. Apply the following role-local guidance.


</team_worker_role>
<!-- OMX:TEAM:ROLE:END -->
