---
title: feat: Add iOS simulator full-function acceptance runner
type: feat
status: active
date: 2026-05-14
origin: https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/187
---

# feat: Add iOS simulator full-function acceptance runner

## Overview

Story #187 要把 Android 已有的 per-function QA contract 扩展到 unsigned iOS simulator lane：安装并启动 `Runner.app` 后，按 `feature_acceptance_plan.json` 逐个执行可到达的 committed function，记录每个 function 的截图和 probe 证据，并产出 `ios_feature_acceptance_report.json`。当前仓库已经具备 Android 侧 `android_feature_acceptance_report.json` 的报告语义，也具备 iOS 启动/首屏截图验收，但 iOS 还没有 Android-parity 的逐功能验收报告。

本计划只覆盖 simulator/unsigned lane。平台控制台交付、device profile export、签名、TestFlight、App Store submission、账号和凭据都保持 readiness 字段或后续工作，不进入本 Story。

---

## Problem Frame

Issue #187 的验收要求是“全功能真实产品验收闭环”在 iOS simulator 上成立，而不是只证明首屏能打开。现状中 `skills/flutter-app-generator/gapp.py` 的 `run_ios_simulator_acceptance` 已能解析 simulator、安装 app bundle、launch、截图并写 `ios_acceptance_report.json`；Android 侧 `skills/flutter-blackbox-acceptance/acceptance.py` 已有 `load_feature_acceptance_plan`、feature journey、`build_android_feature_acceptance_report` 和 `write_android_feature_acceptance_report`。缺口是把同一份 `feature_acceptance_plan.json` 合约应用到 iOS，并把 iOS-specific blockers 机器可读地写入专用报告和 `gapp_manifest.json`。

---

## Requirements Trace

- R1. 安装并启动 iOS simulator app bundle。
- R2. 使用与 Android 相同的 `feature_acceptance_plan.json` contract。
- R3. 对每个 reachable function 记录 per-function screenshot/probe evidence。
- R4. 每次运行都产出 `ios_feature_acceptance_report.json`，包括 blocked runs。
- R5. 报告中记录 per-function status、`exercised`、screenshot/probe refs、action results、blocker codes、simulator identity、untested committed functions。
- R6. iOS 平台 blocker 必须是 machine-readable code，而不是只写自然语言。
- R7. platform-console delivery、device-profile export、signing、TestFlight、App Store submission、credentials 均不纳入实现范围。
- R8. `exercised=true` 只能在 function-specific action/probe 或可验证 state transition 成功后设置；generic tap、等待、首屏截图或无 selector 的 best-effort interaction 不能单独证明功能已被执行。
- R9. `ios_feature_acceptance_report.json` 必须能和 `feature_acceptance_plan.json` 做机器可读 reconciliation：planned/reported/reachable/covered counts、covered ids、untested committed functions、source trace 和 reachability 信息不能静默丢失。
- R10. blocked startup 也必须写出每个 committed reachable function 的 row，状态为 `blocked`、`exercised=false`，继承 startup blocker code，且不能伪造 runtime screenshot/probe evidence。

---

## Scope Boundaries

- 不新增真实设备签名、证书、profile、TestFlight、App Store Connect 或平台账号能力。
- 不把 Android acceptance runner 改成跨平台大重构；只抽取必要的 shared contract/report 语义，避免破坏已通过的 Android Story #186。
- 不声称 simulator runtime pass，除非 `simctl install/launch/screenshot` 和 per-function evidence 都真实可用。
- 不把 review-assets 截图当作 runtime screenshot evidence。
- 不改变 `feature_acceptance_plan.json` 的上游生成语义，除非只做 iOS 消费所需的兼容读取。

### Deferred to Follow-Up Work

- 平台控制台交付与 device profile export：保留为 readiness/manifest 字段，由后续 Story 处理。
- 更精细的 iOS UI automation selector 引擎：本 Story 可先沿用 Android 的 generic action step 语义映射到 conservative `simctl` interactions；若未来需要 widget-level selectors，再单独规划。

---

## Context & Research

### Relevant Code and Patterns

- `skills/flutter-blackbox-acceptance/acceptance.py`：Android 的 `load_feature_acceptance_plan`、`normalize_plan_function`、per-feature action/evidence collection、`build_android_feature_acceptance_report`、`write_android_feature_acceptance_report` 是报告语义和 blocked/dry-run 语义的主要参考。
- `skills/flutter-app-generator/gapp.py`：`run_ios_simulator_acceptance`、`_resolve_ios_simulator`、`_read_ios_bundle_id`、`_write_ios_acceptance` 和 `generate` 中 iOS build/acceptance/manifest wiring 是 iOS 入口点。
- `skills/flutter-app-generator/feature_contract.py`：定义 `feature-acceptance-plan.v1`，包含 `function_id`、`entry_point`、`action_steps`、`expected_evidence`、`platforms`、`blocker_codes` 和 `source_trace`。
- `tests/test_smoke_blackbox_acceptance.sh`：Android dry-run/device mode 都要求基础 report 和 feature report 存在；iOS 应补同等级 smoke coverage。
- `tests/test_smoke_gapp.sh`：当前 both-platform smoke 断言 iOS build、acceptance report、screenshot 和 artifact refs 存在；需要扩展为 iOS feature report parity。

### Institutional Learnings

- `docs/solutions/integration-issues/gcw-appspec-to-apk-blackbox-acceptance-2026-05-12.md` 的关键经验是：build artifact、semantic runtime evidence、closeout/writeback 必须拆分成独立 verdict，不能用 APK/app bundle 存在掩盖 runtime/readback 缺口。

### External References

- 未使用外部资料。仓库内已有 Android full-function acceptance 和 iOS simulator startup patterns，足够支撑本计划。

---

## Key Technical Decisions

- 复用 Android feature acceptance contract，而不是新增 iOS-only plan schema：这样 Story #185/#186 产物能直接驱动 iOS，避免两套 function inventory 分叉。
- 在 `gapp.py` 内实现 iOS simulator feature runner 的入口，并把 shared normalization/report helpers 放在可复用边界：iOS app bundle lifecycle 已在 `gapp.py`，但 report shape 应尽量对齐 `acceptance.py`，降低 Android regressions。
- `ios_feature_acceptance_report.json` 必须在 runtime blocked 时也写出：`CoreSimulatorService`、missing `Runner.app`、missing bundle id、install/launch/screenshot/action failure 都应有 stable blocker code。
- iOS per-function evidence 使用 dedicated feature evidence directory：每个 function 至少保存 screenshot/probe metadata，避免只用首屏截图误报全功能覆盖。
- Manifest/artifact refs 中新增 iOS feature report 字段：`gapp_manifest.json` 的 `artifacts`、`production_bundle`、`artifact_refs` 要能被 GCW/readback 直接定位。
- Report pass/fail semantics must be evidence-gated: a function can be marked `pass` only when its required iOS actions and expected evidence probes succeeded for that function. Unsupported or unverifiable action steps should produce `unsupported_ios_action_step` or `feature_action_failed`, keep `exercised=false`, and contribute to `blocked`/`fail` instead of inflating coverage.

---

## Open Questions

### Resolved During Planning

- 是否需要真实设备或平台签名：不需要，Issue 明确 simulator lane only。
- 是否可以 claim runtime acceptance：当前不能。`xcrun simctl list devices available` 在本机返回 CoreSimulatorService connection invalid/refused，计划阶段记录 blocked/skipped verdict。
- 是否需要改变 Android report：不需要改变行为；只在必要时抽取共享语义或复制 iOS 对应实现，Android tests 必须保持通过。

### Deferred to Implementation

- iOS generic action step 的最终最小映射：实现时根据现有 `action_steps` 样例决定 `simctl io tap/key/text` 的保守映射，不能为了通过测试伪造 evidence。
- 具体 probe 内容：实现时可从 screenshot metadata、launch/process state、simctl command result 中组合，但必须写入 per-function `evidence`。

---

## High-Level Technical Design

> *This illustrates the intended approach and is directional guidance for review, not implementation specification. The implementing agent should treat it as context, not code to reproduce.*

```mermaid
flowchart TD
  A[feature_acceptance_plan.json] --> B[gapp.py iOS acceptance]
  C[Runner.app] --> B
  B --> D[resolve/boot/install/launch simulator]
  D --> E{startup pass?}
  E -- no --> F[ios_feature_acceptance_report.json blocked]
  E -- yes --> G[per-function iOS journeys]
  G --> H[feature_evidence/<function_id>/ screenshots + probes]
  H --> I[ios_feature_acceptance_report.json pass/fail/blocked]
  I --> J[gapp_manifest artifacts/production_bundle/artifact_refs]
```

---

## Implementation Units

- [ ] U1. **Define iOS feature report contract**

**Goal:** 建立 `ios_feature_acceptance_report.json` 的 stable shape，并对齐 Android report 的关键字段。

**Requirements:** R2, R4, R5, R6, R8, R9, R10

**Dependencies:** None

**Files:**
- Modify: `skills/flutter-app-generator/gapp.py`
- Test: `tests/test_gapp_acceptance_status.py`
- Test: `tests/test_smoke_gapp.sh`

**Approach:**
- 复用 `feature-acceptance-plan.v1` 的 normalized function 概念。
- 报告顶层包含 `schema_version`、`timestamp`、`verdict`、`plan_path`、`startup_acceptance`、`runtime_startup_pass`、`simulator`、`plan_function_count`、`reported_function_count`、`committed_reachable_function_count`、`covered_function_ids`、`untested_committed_functions`、`features`。
- 每个 feature 记录 `function_id`、`entry_point`、`source_trace`、`reachability`、`action_steps`、`expected_evidence`、`status`、`exercised`、`action_results`、`evidence`、`blocker_codes`、`skipped_reason`。
- `reported_function_count` 必须等于报告中的 feature row 数；任何 planned committed reachable function 未覆盖时必须出现在 `untested_committed_functions`，不能靠顶层 `verdict` 掩盖遗漏。
- startup blocked 时也要为每个 committed reachable function 写 row：`status=blocked`、`exercised=false`、`blocker_codes` 包含 startup blocker、`evidence` 只能引用 startup/blocker metadata，不能引用伪造的 per-function runtime screenshot。
- iOS schema 建议命名为 `ios-feature-acceptance-report.v1`，不要复用 Android schema 名。

**Execution note:** 先补 report-shape 单元测试或 shell smoke assertions，再实现写报告逻辑。

**Patterns to follow:**
- `skills/flutter-blackbox-acceptance/acceptance.py` 中的 `build_android_feature_acceptance_report`。
- `skills/flutter-blackbox-acceptance/acceptance.py` 中的 `write_android_feature_acceptance_report`。

**Test scenarios:**
- Happy path: 给定两个无 blocker 的 plan functions 和 startup pass，生成 report 时 `feature_count=2` 且 schema/version/count fields 存在。
- Edge case: 给定空 `functions`，report verdict 为 `blocked`，`plan_blocker` 说明没有 functions，`untested_committed_functions` 为空或与 features 一致。
- Error path: 给定 plan parse/load blocker，report verdict 为 `blocked`，blocker code 保留为 machine-readable field。
- Error path: startup blocked 时，报告仍包含所有 committed reachable function rows，且每行 `status=blocked`、`exercised=false`、继承 startup blocker code。
- Reconciliation path: planned committed reachable ids 与 `covered_function_ids`/`untested_committed_functions` 精确互补；缺 row 时测试失败。
- Integration: `tests/test_smoke_gapp.sh` 读取 manifest artifact path 后，能找到 `ios_feature_acceptance_report.json` 并验证 schema。

**Verification:**
- iOS feature report JSON 和 Markdown/summary evidence 可由测试读取，不需要 runtime simulator 才能验证 blocked report shape。

---

- [ ] U2. **Run iOS per-function journeys after startup**

**Goal:** 在 iOS startup acceptance 成功后，按 `feature_acceptance_plan.json` 逐个 function 执行 conservative simulator actions 并采集 evidence。

**Requirements:** R1, R2, R3, R5, R8, R10

**Dependencies:** U1

**Files:**
- Modify: `skills/flutter-app-generator/gapp.py`
- Test: `tests/test_smoke_gapp.sh`

**Approach:**
- 扩展 `run_ios_simulator_acceptance` 或新增相邻 helper，使其能接收 feature plan path 并在 launch 后执行 per-function journeys。
- action step 映射保持保守：`open_home/observe_result/wait/noop` 只等待并截图；back/type/enter 类 step 使用 `simctl` 支持的输入方式；tap/create/start 类 step 只有在能绑定到 function-specific coordinate/selector/probe 或可验证 state transition 时才可计入 exercised。
- fixed/center-point tap 只能作为 diagnostic action 记录在 `action_results`，不能单独把 function 标记为 `exercised=true`。无法可靠执行或验证的 step 记录 `feature_action_failed` 或 `unsupported_ios_action_step`，并保持 `exercised=false`。
- 每个 function 的 evidence 目录使用 sanitized `function_id`，至少产出 function screenshot metadata；可补充 process/launch/probe command output。
- startup failure 时仍写所有 functions 为 `blocked`，blocker 包含 startup blocker code。

**Patterns to follow:**
- Android `collect_feature_journey` 对 action results、evidence summary、status/exercised 的分类。
- iOS `run_ios_simulator_acceptance` 对 `simctl boot/install/launch/screenshot` command result 的记录方式。

**Test scenarios:**
- Happy path: mock/subprocess fake simctl success 时，两个 functions 都被标记 `pass` 或按 action result 正确分类，并产生 distinct screenshot refs。
- Edge case: function 自带 `blocker_codes` 时，即使 startup pass，也保持 `blocked` 且 `exercised=false` 或明确解释未执行。
- Error path: screenshot command 对某个 function 失败时，该 function `status=fail`，blocker 包含 `ios_feature_screenshot_failed`，总体 verdict 为 `fail`。
- Error path: startup blocked 时，所有 functions 都带 startup blocker，`runtime_startup_pass=false`，总体 verdict 为 `blocked`。
- Error path: only generic fixed/center tap succeeds but expected function probe is absent; function remains `exercised=false` with `unsupported_ios_action_step` or `feature_action_failed`.
- Integration: `gapp generate --platform both --allow-blocked-acceptance` 在 simulator 不可用环境仍写出 iOS startup report 和 iOS feature report。

**Verification:**
- 成功环境下可证明 install/launch 后每个 reachable function 都有 screenshot/probe evidence；blocked 环境下可证明没有虚构 runtime pass。

---

- [ ] U3. **Wire iOS feature report into gapp manifest artifacts**

**Goal:** 让 GCW/readback 能从 `gapp_manifest.json`、`production_bundle`、`artifact_refs` 直接定位 iOS full-function acceptance report。

**Requirements:** R4, R5, R6, R9

**Dependencies:** U1, U2

**Files:**
- Modify: `skills/flutter-app-generator/gapp.py`
- Modify: `README.md`
- Test: `tests/test_smoke_gapp.sh`
- Test: `tests/test_smoke_production_metrics_baseline.sh`

**Approach:**
- 在 `manifest["steps"]` 中新增或扩展 `ios_feature_acceptance`，status 使用 `pass|blocked|fail`。
- 在 `manifest["artifacts"]` 中新增 `ios_feature_acceptance_report`，在 `production_bundle` 和 `artifact_refs` 中新增同名 ref。
- 在 Story 158 acceptance mapping、production metrics/evidence-chain readback 中补充 iOS full-function status，避免只显示首屏 acceptance。
- `ios_feature_acceptance_report` 必须在 `manifest["artifacts"]`、`manifest["production_bundle"]`、`manifest["artifact_refs"]` 三处使用同一份 report path/ref；GCW/readback 不应需要解析 human report 才能定位。
- README 默认输出说明增加 iOS feature acceptance report，但明确仅当 iOS lane 执行/blocked report 写出时存在。

**Patterns to follow:**
- `gapp.py` 中 Android `android_feature_acceptance_report` artifact wiring。
- `tests/test_smoke_gapp.sh` 中 artifact existence assertions。

**Test scenarios:**
- Happy path: both-platform run 后 manifest artifacts 包含 `ios_feature_acceptance_report` path，且 artifact ref exists。
- Error path: iOS simulator blocked 且 `--allow-blocked-acceptance` 时，manifest status 为 `blocked`，但 artifact path/ref 仍存在。
- Readback path: manifest artifacts、production_bundle、artifact_refs 三处都能定位同一份 `ios_feature_acceptance_report.json`，且 status 与 report verdict 一致。
- Integration: product report/production bundle 不把 iOS feature report 缺失误判为 pass。

**Verification:**
- GCW handoff 只读 manifest 就能判断 iOS feature acceptance 的 pass/blocked/fail 以及报告路径。

---

- [ ] U4. **Add focused automated coverage for blocked and report-only paths**

**Goal:** 在没有可用 CoreSimulatorService 的 CI/本机环境中，也能验证 blocked report 产物和 schema，不把 runtime 不可用误判为实现失败。

**Requirements:** R4, R6, R7, R8, R9, R10

**Dependencies:** U1, U3

**Files:**
- Create: `tests/test_ios_feature_acceptance_report.py`
- Modify: `tests/test_smoke_gapp.sh`

**Approach:**
- 新增 Python focused test，直接加载 `gapp.py` helpers 或用 fake subprocess 模拟 simctl unavailable/startup pass/action failure。
- 覆盖 missing app bundle、simctl unavailable、missing bundle id、function action failure、screenshot failure 等 blocker code。
- 覆盖 false-positive guard：generic tap/首屏截图/等待成功但 function-specific probe 缺失时，feature 不得 `exercised=true`。
- 覆盖 report reconciliation：plan ids、reported ids、covered ids、untested ids 和 per-feature `source_trace`/`reachability` 保持一致。
- Shell smoke 只断言 report exists/schema/artifact wiring，不要求本机 simulator pass。

**Patterns to follow:**
- `tests/test_feature_contract.py` 的 direct module load style。
- `tests/test_gapp_acceptance_status.py` 的 focused manifest/status assertions。

**Test scenarios:**
- Error path: `CoreSimulatorService` unavailable fake result 生成 `ios_feature_acceptance_report.json`，verdict `blocked`，blocker code stable。
- Error path: app bundle missing 仍写 report，不抛出未捕获异常。
- Happy path: fake successful per-function run 写出 per-function screenshot/probe refs 和 `untested_committed_functions=[]`。
- Error path: startup blocked report contains blocked rows for all committed reachable functions and no fabricated per-function runtime screenshot/probe refs.
- Scope boundary: report/manifest 不出现 signing、TestFlight、App Store submission required 字段。

**Verification:**
- 在无 simulator 环境中 focused tests 能通过并证明 blocked artifact semantics。

---

- [ ] U5. **Run acceptance readback and update phase evidence**

**Goal:** 实现完成后用真实或 blocked runtime evidence 对 issue acceptance criteria 做 truthful closeout。

**Requirements:** R1, R2, R3, R4, R5, R6, R7, R8, R9, R10

**Dependencies:** U2, U3, U4

**Files:**
- Modify: `docs/stories/141/README.md` only if the repo uses story docs for closeout notes
- Test: `test_output/*` generated by implementation verification only, not committed unless repo convention requires it

**Approach:**
- 在 simulator 可用环境运行 both-platform generation/readback，验证 `ios_feature_acceptance_report.json`。
- 若 CoreSimulatorService 仍不可用，保留 blocked verdict，确保 report、manifest、artifact refs、blocker code 全部存在。
- closeout readback 必须列出 `plan_function_count`、`reported_function_count`、`committed_reachable_function_count`、`covered_function_ids`、`untested_committed_functions`，并说明 `exercised=true` 的证据来源。
- closeout 文案必须区分 plan/implementation/runtime：不能把 blocked simulator 环境写成功能 pass。

**Patterns to follow:**
- `docs/solutions/integration-issues/gcw-appspec-to-apk-blackbox-acceptance-2026-05-12.md` 的 PASS/PARTIAL/BLOCKED 分离方式。

**Test scenarios:**
- Integration: simulator available 时，对 generated app 的所有 plan functions 都有 per-function evidence。
- Error path: simulator unavailable 时，issue acceptance 中 R1-R3 runtime execution 标记 blocked，R4-R6 artifact/blocker semantics 标记可验证。
- Error path: generic tap 或截图存在但 probe/state transition 不足时，issue acceptance 不能 claim all functions exercised。
- Scope boundary: closeout 不要求 platform-console/device-profile/signing credentials。

**Verification:**
- Final readback 包含 report path、schema、verdict、plan/report reconciliation counts、covered ids、untested ids、simulator identity/blocker、artifact refs、`exercised=true` evidence basis 和 acceptance-criteria mapping。

---

## System-Wide Impact

- **Interaction graph:** `gapp generate` 会在 iOS build 后进入 startup acceptance，再进入 per-function feature acceptance，并把结果汇总到 manifest/product bundle。
- **Error propagation:** iOS runtime failures 应传播为 structured blockers 和 non-pass status；`--allow-blocked-acceptance` 允许保留 artifacts，但不能把 status 改成 pass。
- **State lifecycle risks:** 部分 function 已执行、后续 function blocked/fail 时，报告必须保留已采集 evidence 和 untested list。
- **API surface parity:** Android `android_feature_acceptance_report.json` 不应被重命名或破坏；iOS 新增 parallel `ios_feature_acceptance_report.json`。
- **Integration coverage:** 需要同时覆盖 direct helper tests、`gapp_manifest.json` artifact wiring、shell smoke readback。
- **Unchanged invariants:** `feature_acceptance_plan.json` 仍由 `feature_contract.py` 生成；platform-console/device-profile/signing 仍不是 simulator lane 的 required delivery。

---

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| CoreSimulatorService 在本机/CI 不可用导致 runtime 无法真实执行 | blocked report 必须每次写出，并用 focused tests 验证 schema 与 blocker code |
| iOS action step 映射过度乐观，导致假 exercised | 对 unsupported/failed action 标记 blocker，只有真实 screenshot/probe 成功才置 `exercised=true` |
| 改动 Android shared helpers 引入回归 | 优先新增 iOS helper 或小范围抽取；保留 `tests/test_smoke_blackbox_acceptance.sh` |
| Manifest artifact refs 漏字段，GCW readback 找不到报告 | U3 将 `artifacts`、`production_bundle`、`artifact_refs` 一起纳入测试 |
| 把平台交付误纳入范围 | README、report、manifest 继续标注 simulator/unsigned lane 和 out-of-scope platform delivery |

---

## Documentation / Operational Notes

- README 要补充 `ios_feature_acceptance_report.json` 的输出位置和 simulator-only 语义。
- phase closeout 要使用真实 report verdict；如果 simulator blocked，只能 claim artifact/report/blocker semantics delivered，不能 claim runtime full-function pass。
- 当前计划阶段的本机 `xcrun simctl list devices available` 仍因 CoreSimulatorService connection invalid/refused 失败，因此 runtime acceptance 是 blocked/skipped。

---

## Sources & References

- Origin issue: https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/187
- Upstream dispatch evidence: https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/187#issuecomment-4451778377
- Related code: `skills/flutter-app-generator/gapp.py`
- Related code: `skills/flutter-blackbox-acceptance/acceptance.py`
- Related code: `skills/flutter-app-generator/feature_contract.py`
- Related tests: `tests/test_smoke_gapp.sh`
- Related tests: `tests/test_smoke_blackbox_acceptance.sh`
- Institutional learning: `docs/solutions/integration-issues/gcw-appspec-to-apk-blackbox-acceptance-2026-05-12.md`
