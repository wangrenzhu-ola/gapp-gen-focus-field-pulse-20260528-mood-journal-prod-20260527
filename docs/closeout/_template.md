# Issue Closeout Summary — Template

> Copy this file to `docs/closeout/issue-<N>-summary.md` when an OMX-pipeline
> shipped issue closes. Five fields, no extra sections; if you need run detail,
> link out to the PR or to a sibling document. **Do not paste `.omx/` ledger
> contents into this file** — those are run artifacts (origin R6).

```yaml
issue_id: "<issue number, e.g. 145>"
story_count: <integer>          # number of OMX ultragoal stories created
fix_loop_count: <integer>       # Story-level BLOCK → fix → re-run PASS cycles
final_verdict: PASS | BLOCKED-OUT-OF-SCOPE
primary_pr_url: "<URL of the integration PR>"
```

## Optional appendix

- Linked Story PRs (one per Story; see runbook §8 "PR 入库 + 关闭归档").
- Notes on fix-loop drivers (what blocked, what unblocked).
- Reference to the run's `omx ultragoal status` snapshot at PASS.
