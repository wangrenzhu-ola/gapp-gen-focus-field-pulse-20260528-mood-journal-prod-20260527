# Issue 139 Operator Runbook — OMX Pipeline App Factory

> Status: active. This runbook supersedes the legacy `gapp goal` / `gapp queue …` /
> `gapp board` multi-Story dispatch surfaces, which now refuse and redirect here.

This is the operator runbook for shipping a multi-Story Flutter MVP with the
OMX pipeline (`omx ralplan` → `omx ultragoal` → `omx team` → `omx ultraqa`).
`/gapp` owns the orchestration envelope: it classifies production intents,
emits the brief / feature-inventory refs, records OMX run + ledger paths, and
writes the fail-closed `package_quality_verdict.json`. OMX owns the execution
team that implements Stories and produces worker / Story / ultraqa evidence.
Production-package or runtime-mobile-screenshot intents through `gapp generate`
therefore enter the embedded OMX production lane; Hermes/manual preview and the
legacy local-only Flutter path cannot satisfy that acceptance.

> **Authoritative flag literals come from `omx <subcmd> --help` at runtime**, not
> from this document. OMX flag spellings move between releases; this runbook
> describes semantics and intent, not exact strings. Where a literal appears
> below, treat it as illustrative.

---

## 1. 前置

- 主仓库 worktree 是干净的且基线已对齐 `origin/main`。
- `appspec.json` (或 `appspec.yaml`) 已落到仓库内（最常见路径：`examples/appspec.<slug>.yaml` 或 `appspec.json` 仓库根）。
- 已确认 `omx --help` 列出的子命令至少包含 `ultragoal` 和 `team`。
  - `ralplan` 与 `ultraqa` 在某些 OMX 版本中是独立子命令；在其它版本里是 `omx team` 中可由 role 提示驱动的角色。本运行手册第 3 节 / 第 6–7 节给出两种形态的写法。
- 操作员有权在仓库内创建 `.omx/` 运行时目录（`.gitignore` 必须排除该目录；本仓库已默认排除 build/test 输出目录）。

---

## 2. 产 brief & feature-inventory

```bash
bin/gapp brief examples/appspec.<slug>.yaml \
  --issue https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/<N>

bin/gapp feature-inventory examples/appspec.<slug>.yaml
```

期望输出：

- `.omx/ultragoal/brief.md`：`# Intent` / `## Constraints` / `## Acceptance Criteria` /
  `## Out of Scope` / `## Lineage` 五段都齐；`Lineage` 段落的 `appspec` 与
  `feature_inventory` 路径与下面将要 commit 的 JSON 文件一致。
- `feature_inventory.json`：仓库根目录；类型为数组；每条 feature 含
  `feature_id`、`name`、`class`、`acceptance_criteria`、`appspec_refs`、`depends_on`，
  且能通过 `docs/feature-inventory-schema.json` 校验（可用 `python3 -c "import json,jsonschema; jsonschema.validate(...)"` 自检，
  本仓库无强制依赖 jsonschema，操作员可按需安装）。

**操作员检查项：**

- [ ] `.omx/ultragoal/brief.md` 单段 < 500 字（超出说明 ralplan 容易切不出干净 Story）。
- [ ] `feature_inventory.json` 数组长度 ≥ AppSpec 的 (pages + flows + permissions + acceptance) 之和。
- [ ] `feature_inventory.json` 已 `git add` 并 commit；`.omx/ultragoal/brief.md` 不入 git。

### 2.1 `gapp generate` 内嵌生产通道

当 intent 含 `产包`、`手机端截图`、`preview package`、`runtime screenshot` 等
生产验收词时，`bin/gapp generate ...` 不再进入旧的本地 Flutter/manual-preview
路径。它会在输出目录内生成：

- `omx/brief.md` 与 `feature_inventory.json`：由 gapp 负责的 orchestration 输入。
- `omx/run.json` 与 `omx/ledger.jsonl`：gapp 记录的 OMX 运行 envelope、期望阶段
  (`ralplan` / `ultragoal` / `team` / `story_ultraqa` / `integration_ultraqa`) 与真相边界。
- `package_quality_verdict.json`：唯一生产质量结论；缺 OMX CLI、缺 Story/team/ultraqa
  evidence、缺产包引用或缺运行时手机截图证据时必须 `BLOCK`。

测试或离线回放可用 `--omx-evidence-dir <dir>`（或环境变量
`GAPP_OMX_EVIDENCE_DIR`）提供 mocked OMX evidence；目录至少包含
`stories.json`、`ledger.jsonl`、`team_runs.json`、`ultraqa_story.json`、
`ultraqa_integration.json`、`package_artifacts.json`。只有这些证据完整且 PASS 时，
`package_quality_verdict.json` 才能 `PASS`。mock 只替代 OMX readback，不改变真相边界：
gapp owns orchestration，OMX owns execution team evidence。

---

## 3. ralplan 拆 Story

`ralplan` 的角色：把 `brief.md` 切成 N 个 Story，每个 Story 含 `title` /
`objective` / `acceptance_evidence` (引用某条 `feature_id`) / `depends_on`。

**首选：`omx ralplan` 直命令**（若本机存在）：

```bash
omx ralplan --help     # 以 --help 实时输出为准
omx ralplan --brief .omx/ultragoal/brief.md
```

**回退：用 `omx team` 加 role 提示**（如果本机没有独立 `omx ralplan`）：

```bash
omx team 1:planner "Read .omx/ultragoal/brief.md and feature_inventory.json. \
Produce a Story array (title/objective/acceptance_evidence/depends_on) suitable \
for omx ultragoal create-goals --brief-file. Each story.acceptance_evidence \
must reference one feature_id from feature_inventory.json."
```

**操作员检查项：**

- [ ] 每条 Story 的 `acceptance_evidence` 引用的 `feature_id` 在 `feature_inventory.json` 内存在。
- [ ] 拆出来的 Story 个数与 `feature_inventory.json` 内 `class != metadata/assets` 的条数大致相当（数据点：番茄钟 ≈ 3–4，库存类 ≈ 5–7）。
- [ ] `depends_on` 链不出现环；用 `python3 -c "import json,sys; ..."` 拓扑排序自检即可。

---

## 4. ultragoal 落账

`ultragoal` 是本 issue 期间唯一的事实账本：

```bash
omx ultragoal --help
omx ultragoal create-goals --brief-file .omx/ultragoal/brief.md
# 或：echo "<stories-json>" | omx ultragoal create-goals --from-stdin
```

完成后核对：

- [ ] `.omx/ultragoal/goals.json` 包含每条 Story（`G001` / `G002` …）。
- [ ] `.omx/ultragoal/ledger.jsonl` 至少有 `created` 类型的事件。
- [ ] 主仓库内**未**新增 `docs/runs/`、`docs/evidence/`、`docs/handoffs/` 等长期落盘目录；运行 artifact 只在 `.omx/` 下。

---

## 5. 启动 team

每个 ready 状态的 ultragoal goal 触发一个 `omx team`。互不依赖的 goal 之间真并行；`depends_on` 链由 ultragoal 顺序释放。

```bash
omx team --help
# 推荐：3 个 executor（implementer / reviewer / tester），worker 默认在独立 worktree
omx team 3:executor "<Story G00X 的 objective 原文>"
```

**N:role 选择经验：**

- 单 Story 单功能小改：`1:executor` 即可（worktree 隔离仍生效）。
- 多 page / 多 flow / 含权限申请 / 含数据持久化：`3:executor`（implementer + reviewer + tester）。
- 含 UI 设计意图：`4:executor`（额外加 designer 角色）。

**注意事项：**

- 不要并行启动 > worktree 容量的 team；典型工作机用 3–4 个 worktree 是上限。
- `omx team status <team-name>` / `omx team await <team-name>` 用于轮询完成；不要用 `sleep` 轮询。

---

## 6. Story 级 ultraqa（每 Story 一次）

每个 team 完成后跑一次 Story 级 ultraqa；它必须读 `feature_inventory.json` 中
该 Story `acceptance_evidence` 指向的 feature，逐条核对 `acceptance_criteria`。

**首选：`omx ultraqa` 直命令**（若本机存在）：

```bash
omx ultraqa --help    # 以 --help 实时输出为准
omx ultraqa --story G00X    # 或同等的 Story 上下文路由参数
```

**回退：`omx team` 加 reviewer 角色**：

```bash
omx team 1:reviewer "Run Story-level acceptance for goal G00X. \
Read feature_inventory.json, locate acceptance_evidence feature_id, \
verify acceptance_criteria in the produced source/binary. \
Verdict: PASS / BLOCK with reasons."
```

**BLOCK 闭环（origin R5.1）：**

```
ultraqa BLOCK
  └─ omx ultragoal checkpoint --goal-id G00X --status blocked --evidence "<reasons>"
  └─ omx team resume <team-name>            # 优先 resume；不可用就重启 omx team N:executor
  └─ 重跑 ultraqa
  └─ 闭环 ≥ 3 次仍 BLOCK ──► escalate 人工
```

**操作员检查项：**

- [ ] PASS 后 `omx ultragoal checkpoint --goal-id G00X --status complete --evidence <ultraqa-readback>` 必须立刻落账。
- [ ] BLOCK 时阈值默认 3 次；超过即写 `docs/closeout/issue-<N>-summary.md` 中标 `final_verdict: BLOCKED-OUT-OF-SCOPE` 并升级。

---

## 7. 集成级 ultraqa

全部 Story PASS 后跑一次集成级 ultraqa：

**首选：**

```bash
omx ultraqa --integration    # 或同等参数；以 --help 为准
```

**回退：**

```bash
omx team 1:reviewer "Run integration-level acceptance for issue <N>. \
Read every Story G00X output and verify the assembled APK / source repo \
satisfies all acceptance entries from the original AppSpec, end-to-end. \
Verdict: PASS / BLOCK with route classification (local / global)."
```

**BLOCK 路由：**

- 局部原因（单个 Story 实现退化）→ 退到对应 Story 的第 6 节流程。
- 全局原因（acceptance 表述本身不可达 / Story 划分错）→ 回到第 3 节 ralplan steer
  （`omx ultragoal steer --kind <split_subgoal|revise_pending_wording|...>`）。

---

## 8. PR 入库 + 关闭归档

- **每 Story 一 PR**：每个 team 的 worktree branch 直接 PR；`feature_inventory.json` 与 `appspec.*` 跟主分支同步。
- 集成级 PASS 之后填 `docs/closeout/issue-<N>-summary.md`：5 字段（`issue_id` / `story_count` / `fix_loop_count` / `final_verdict` / `primary_pr_url`）；模板见 `docs/closeout/_template.md`。
- 关闭 issue 时在评论区 link 到该 closeout 摘要文件。

---

## 9. 排错 FAQ

- **`bin/gapp goal "..."` 仍能跑？** 不可能 —— U3 已硬封禁。如果你看到了输出而非
  redirect 文案，意味着你跑的是某个旧 worktree 内的 `bin/gapp`。在主仓库
  `git status` 一下，确认在 issue-139 PR 的 branch。
- **`omx ralplan` / `omx ultraqa` 报 "unknown command"。** 走第 3 / 第 6 / 第 7 节
  的「回退」分支，用 `omx team` + role 提示即可；不要在本仓库内自建 dispatcher。
- **`.omx/` 目录被 git 追踪了？** `.gitignore` 漏了 `.omx/`。补一行 `.omx/` 即可
  ——这是 R6 「不长期落盘 run artifact」的硬约束。
- **`feature_inventory.json` diff 一直在变？** 检查 AppSpec 是否被改过；同一
  AppSpec 跑两次必须 byte-identical（`gapp feature-inventory` 的不变量）。
- **`omx team` 在 Codex App / 非 tmux 环境跑不起来？** 先在 shell 里手动起 OMX
  CLI；`omx team` 是 tmux runtime 子命令。

---

## 关闭口径自检清单（origin R7）

- [ ] 已用本 runbook 跑通 ≥ 3 个 issue 的 OMX pipeline 全流程。
- [ ] 其中 ≥ 1 个 issue 完整出现 Story 级 BLOCK → 修复 → 重跑 PASS 闭环。
- [ ] 每个 issue 都有 `docs/closeout/issue-<N>-summary.md`，5 字段填齐。
- [ ] PR 关联本规划文档（`docs/plans/2026-05-26-001-refactor-gapp-omx-pipeline-handoff-plan.md`）和本 runbook。
