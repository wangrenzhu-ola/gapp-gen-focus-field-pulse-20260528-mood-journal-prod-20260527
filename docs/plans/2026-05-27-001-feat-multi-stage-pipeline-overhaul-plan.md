---
title: "feat: gapp 多阶段流水线改造——对齐 autobya 完成度"
type: feat
status: active
date: 2026-05-27
issue: https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/148
---

# gapp 多阶段流水线改造——对齐 autobya 完成度

## Summary

将 gapp 的产 app 流水线从"单次 dispatch + 祈祷 worker 不挂"改造为 5 阶段结构化流水线，每阶段有独立验证门控。核心改变：引入 PRD 深度生成（page-data matrix + file blueprint）、设计系统强制执行（反模式扫描 + CustomPainter 要求）、分批实现与验证、UI polish pass、以及最终集成 review。目标：从当前 1 个 main.dart 提升到 10-12 页面 + 20-30 个 dart 文件的完整 app 产出。

---

## Problem Frame

gapp 当前产出的 app 完成度远低于同类工具 autobya。autobya 的 dristal 示例有 31 个 dart 文件、14 页面、完整 IAP/SQLite/Canvas 绘制；而 gapp 产出只有 1 个 main.dart、5 个纯 UI 壳页面。根本原因是 gapp 缺少 PRD 深度、多阶段验证、设计强制和 worker 上下文。

---

## Requirements

- R1. 从 screen blueprints 和 style guide 生成完整 PRD（包含 page-data 依赖矩阵、file blueprint、functional contracts）
- R2. 实现 5 阶段流水线：PRD → Implement → Compliance → Polish → Review，每阶段有验证门控
- R3. 设计系统变为 hard constraint：禁止纯白/灰背景、禁止空 onPressed、强制 CustomPainter 层级背景
- R4. 每页面必须有 must_show 组件实现验证（不是只写一句 purpose）
- R5. Worker 产出的代码必须通过 `flutter analyze` 零错误 + `flutter build apk` 编译成功
- R6. 最终产出 ≥10 个 dart 文件、≥5 页面实现（带真实业务逻辑而非 UI 壳）
- R7. 反模式扫描：无空 onPressed/onTap、无 TODO/FIXME、无 mock data、无 `Center(child: Text('暂无数据'))`

---

## Scope Boundaries

- 不改变 OMX 外部 CLI 本身（omx team/ultragoal 是外部工具）
- 不做 iOS compliance 或 IAP 集成（这是 autobya Stage 3，我们先聚焦核心完成度）
- 不做实际 App Store 发布流程
- 市场创意阶段维持现有逻辑不变（已经工作）

### Deferred to Follow-Up Work

- IAP 集成（autobya Stage 3B）：单独 PR
- iOS Compliance/ATT（autobya Stage 3A）：单独 PR
- XcodeMonkey 自动化测试：单独 PR

---

## Context & Research

### Relevant Code and Patterns

- `skills/flutter-app-generator/gapp.py` — 所有流水线逻辑所在
- `skills/flutter-app-generator/source_repo.py` — 发布流程
- `generate_embedded_omx_production_lane()` — 当前主 orchestrator
- `render_brief_markdown()` — brief 渲染
- `derive_feature_inventory()` — feature 提取
- `_derive_ultragoal_stories()` — story 派生
- `_monitor_omx_team()` — team 监控
- `write_creative_stage_artifacts()` — 创意阶段（含 style guide、blueprints）

### autobya 架构要点

- 5 stage 序列执行（S3A/S3B 并行）
- 每 stage 有独立 tracker 文件（.claude/stageN/xxx_tracker.md）
- PRD 包含 39 项验证 checklist
- 实现使用 parallel packages（3-5 文件一批）
- UI polish 是单独 stage，batch-based 逐页打磨
- 设计系统有 9 项"视觉独特性核心判断"
- completion evidence 需要跨所有 stage tracker 无残留

---

## Key Technical Decisions

- **PRD 生成方式**：在 gapp.py 内用函数从 appspec + style_guide + screen_blueprints 合成结构化 PRD，而非调用外部 LLM。这保证确定性和可测试性。
- **Stage 执行模型**：不像 autobya 用 WebSocket 中继整个 Claude 会话，而是将每个 stage 作为一次独立的 `omx team` dispatch，brief 中携带当前 stage 的具体指令和验收标准。
- **Stage 状态存储**：使用 `output_root/pipeline_state/` 目录下的 JSON tracker 文件，而非 .claude/ 目录。
- **门控验证**：每个 stage 完成后调用 Python 函数验证产出（文件存在性、`flutter analyze`、反模式 grep），不通过则重跑该 stage。
- **向后兼容**：`--no-omx-team-monitor` 保留现有单次 dispatch 行为；新流水线通过 `--pipeline` 或默认启用。

---

## Open Questions

### Resolved During Planning

- **Q: stage 之间如何传递上下文？** → 每个 stage 的 worker 收到完整 PRD + file blueprint + 当前 stage 的 tracker JSON，通过 `omx team` 的 brief 文件传递。
- **Q: flutter analyze 如何在 CI-less 环境执行？** → gapp 本身调用 `subprocess.run(["flutter", "analyze"])` 直接验证。

### Deferred to Implementation

- 具体的反模式正则表达式列表需要在实现时从 autobya 的规则中提取
- `omx team` worker 是否能可靠读取 output_root 下的长文件（PRD 可能 500+ 行）

---

## High-Level Technical Design

> *This illustrates the intended approach and is directional guidance for review, not implementation specification.*

```
Intent → Market Intelligence → Creative Stage
          ↓
      [Stage 1: PRD Generation]
      Input:  appspec + style_guide + screen_blueprints
      Output: output_root/pipeline_state/prd.md
              output_root/pipeline_state/file_blueprint.json
              output_root/pipeline_state/page_data_matrix.json
      Gate:   ≥10 pages planned, every page has file mapping, data model defined
          ↓
      [Stage 2: Implementation]
      Input:  PRD + file_blueprint + stories_input.json
      Exec:   omx team 3:executor (brief=stage2_brief.md)
      Output: generated/app_name/lib/**/*.dart
      Gate:   flutter analyze == 0 errors, flutter build apk succeeds,
              all files in blueprint exist, no anti-patterns
          ↓
      [Stage 3: Design Polish]
      Input:  generated project + design_system.md
      Exec:   omx team 1:executor (brief=stage3_brief.md)
      Output: modified dart files with CustomPainter, animations, themes
      Gate:   每页有 ≥1 CustomPainter, 无纯白背景, 无空 onPressed
          ↓
      [Stage 4: Integration Review]
      Input:  generated project
      Exec:   flutter analyze + flutter test + anti-pattern scan
      Output: review_report.json
      Gate:   0 errors, 0 anti-patterns, all pages navigable
          ↓
      [PASS → Auto-publish source repo]
```

---

## Implementation Units

- U1. **PRD 生成器 (`_generate_prd`)**

**Goal:** 从 appspec + creative outputs 生成完整 PRD（page-data matrix、file blueprint、data models、functional contracts）

**Requirements:** R1, R4, R6

**Dependencies:** None

**Files:**
- Modify: `skills/flutter-app-generator/gapp.py`
- Create: `skills/flutter-app-generator/prd_generator.py`
- Test: `tests/test_prd_generator.py`

**Approach:**
- 从 appspec pages（含 must_show）生成 page-data 依赖矩阵
- 从 style_guide 生成设计规范节（精确到颜色代码、字体、圆角、动画时长）
- 生成 file_blueprint.json：每个 dart 文件的路径、职责、对应 PRD 条目
- 每页面产出 functional contract：入口 UI → 行为 → 状态 → 持久化 → 刷新
- 输出 state_ownership_table：每个实体的唯一写入方、订阅方

**Patterns to follow:**
- `render_brief_markdown()` 的结构化渲染模式
- `derive_feature_inventory()` 的确定性派生模式

**Test scenarios:**
- Happy path: 5-page appspec with must_show → 生成的 PRD 包含 ≥5 page entries、≥3 data models、file_blueprint 有 ≥15 个文件
- Happy path: style_guide 有 colors/typography → PRD design spec 节包含精确 HEX 值和 font family
- Edge case: must_show 为空的 page → 仍然生成 page entry 但 functional_contract 标记为 "UI only"
- Edge case: 无 style_guide → 生成默认 Material 3 设计规范

**Verification:**
- `python3 -c "from prd_generator import generate_prd; ..."` 可独立运行
- 产出的 file_blueprint.json 可被 Stage 2 brief 直接引用

---

- U2. **Stage 执行引擎 (`_run_pipeline_stages`)**

**Goal:** 编排 4 个 stage 的顺序执行，每个 stage 之间有门控验证

**Requirements:** R2, R5

**Dependencies:** U1

**Files:**
- Modify: `skills/flutter-app-generator/gapp.py`
- Create: `skills/flutter-app-generator/pipeline_stages.py`
- Test: `tests/test_pipeline_stages.py`

**Approach:**
- 定义 `PipelineStage` dataclass：name、brief_template、gate_function、max_retries
- `run_pipeline()` 函数：顺序执行 stages，每个 stage 后调用 gate_function
- Gate 失败 → 记录失败原因到 ledger → 重跑该 stage（最多 3 次）
- 每个 stage 的 brief 自动注入：PRD 路径、file_blueprint 路径、当前 stage 的具体指令
- pipeline_state/ 目录保存每 stage 的 tracker.json

**Patterns to follow:**
- `_monitor_omx_team()` 的 poll + timeout 模式
- `evaluate_embedded_omx_evidence()` 的 check-based 门控模式

**Test scenarios:**
- Happy path: 所有 stages 一次通过 → pipeline 返回 PASS，每个 stage tracker 标记 complete
- Error path: Stage 2 gate 失败（flutter analyze 有错误）→ 重试 1 次后通过
- Error path: Stage 2 连续 3 次失败 → pipeline 返回 BLOCK，记录失败 stage 和原因
- Edge case: `--no-pipeline` flag → 退回到现有单次 dispatch 行为

**Verification:**
- mock gate functions 模拟各种通过/失败组合
- 验证 pipeline_state/ 下生成了每个 stage 的 tracker

---

- U3. **Stage 2 实现 Brief 模板**

**Goal:** 生成 Stage 2（代码实现）的 worker brief，包含完整 PRD、file blueprint 和具体实现指令

**Requirements:** R2, R4, R6

**Dependencies:** U1, U2

**Files:**
- Modify: `skills/flutter-app-generator/pipeline_stages.py`
- Test: `tests/test_pipeline_stages.py`

**Approach:**
- Brief 包含：完整 PRD 文本（内联）、file_blueprint.json（按模块分组）、page-data matrix
- 明确指令：按 file_blueprint 逐文件实现，每个文件实现完整业务逻辑
- 禁止清单：不得留空 onPressed、不得用 TODO/FIXME 占位、不得用 mock data
- 验收标准：所有 blueprint 文件必须存在且含有实际逻辑

**Patterns to follow:**
- 现有 `_dispatch_omx_team()` 的 brief 传递方式

**Test scenarios:**
- Happy path: 从 PRD 生成的 brief 包含所有 planned files 列表
- Happy path: brief 中包含反模式禁止清单
- Edge case: PRD 超过 2000 行 → brief 使用文件路径引用而非内联

**Verification:**
- 生成的 stage2_brief.md 可被 `omx team` 直接消费

---

- U4. **Stage 2 门控：编译验证 + 反模式扫描**

**Goal:** Stage 2 完成后验证代码质量——编译通过 + 无反模式

**Requirements:** R5, R7

**Dependencies:** U2

**Files:**
- Create: `skills/flutter-app-generator/stage_gates.py`
- Test: `tests/test_stage_gates.py`

**Approach:**
- `verify_stage2(project_dir)` 函数：
  1. `flutter analyze` → 必须零错误（warning 可接受）
  2. `flutter build apk --release` → 编译成功
  3. 反模式 grep 扫描所有 .dart 文件：
     - 空 `onPressed: () {}`（正则：`onPressed:\s*\(\)\s*\{\s*\}`)
     - `// TODO`、`// FIXME`
     - `Center(child: Text(`（无意义 empty state）
     - `print(` 调试残留（非 debugPrint）
  4. file_blueprint 对照：所有 planned 文件必须存在
- 返回 `GateResult(passed=bool, errors=list, warnings=list)`

**Patterns to follow:**
- `evaluate_embedded_omx_evidence()` 的 check dict 结构
- `source_repo.py` 中的 `collect_source_audit()` 审计模式

**Test scenarios:**
- Happy path: 完整项目通过所有检查 → GateResult(passed=True)
- Error path: flutter analyze 有 3 个 error → passed=False, errors 包含 analyze 输出
- Error path: 有空 onPressed → passed=False, errors 列出具体文件和行号
- Error path: file_blueprint 中的 3 个文件缺失 → passed=False, errors 列出缺失文件
- Edge case: flutter 命令不存在 → passed=False, errors 说明环境缺失

**Verification:**
- 可用 mock 项目目录测试各种通过/失败组合

---

- U5. **Stage 3 设计 Polish Brief + 门控**

**Goal:** Stage 3 给 worker 发送设计打磨指令，验证视觉丰富度

**Requirements:** R3

**Dependencies:** U2, U4

**Files:**
- Modify: `skills/flutter-app-generator/pipeline_stages.py`
- Modify: `skills/flutter-app-generator/stage_gates.py`
- Test: `tests/test_stage_gates.py`

**Approach:**
- Stage 3 Brief 包含：design_system.md（精确参数）、当前每页面的 must_show + 视觉要求
- 明确指令：
  - 每页面添加 CustomPainter 背景层（参照 style_guide colors 精确值）
  - 添加 entry animation（AnimationController, 200-400ms page transition）
  - 替换所有纯白/灰背景为主题渐变或层级背景
  - custom NavigationBar（非系统默认）
- Gate 验证：
  - grep 所有 page 文件检查 `CustomPainter` 或 `CustomPaint` 关键字
  - 检查 main theme 不含 `Colors.white` 作为 scaffold background
  - 检查有 AnimationController 使用

**Test scenarios:**
- Happy path: 项目含 CustomPainter 和动画 → gate passed
- Error path: 3/5 page 无 CustomPainter → gate failed，报告缺失页面
- Error path: scaffold background 是 Colors.white → gate failed

**Verification:**
- 可用 mock .dart 文件测试 grep 规则

---

- U6. **Stage 4 集成 Review + 最终验证**

**Goal:** 最终集成验证——编译、测试、导航可达性、截图

**Requirements:** R5, R6, R7

**Dependencies:** U4, U5

**Files:**
- Modify: `skills/flutter-app-generator/stage_gates.py`
- Modify: `skills/flutter-app-generator/gapp.py`
- Test: `tests/test_stage_gates.py`

**Approach:**
- `verify_stage4(project_dir, appspec)` 函数：
  1. flutter analyze == 0 errors
  2. flutter build apk --release 成功
  3. 反模式扫描（同 Stage 2）
  4. 文件计数：lib/ 下 .dart 文件 ≥10
  5. 页面导航：检查每个 appspec page 在代码中有对应 route 或 widget 引用
  6. 如 iOS simulator 可用：启动 app + 截图每页
- Gate 通过 → 写入 `review_report.json`
- 整体 pipeline verdict 更新为 PASS

**Test scenarios:**
- Happy path: 完整项目通过所有 Stage 4 检查 → PASS
- Error path: dart 文件只有 5 个 → BLOCK (要求 ≥10)
- Edge case: simulator 不可用 → 跳过截图，其他检查继续

**Verification:**
- review_report.json 包含每项检查的 pass/fail 和 evidence

---

- U7. **集成到 `generate_embedded_omx_production_lane`**

**Goal:** 将多阶段流水线集成到现有生产 lane，替换单次 dispatch

**Requirements:** R2

**Dependencies:** U1, U2, U3, U4, U5, U6

**Files:**
- Modify: `skills/flutter-app-generator/gapp.py`
- Test: `tests/test_gapp_embedded_omx_production_lane.py`

**Approach:**
- 在 stories_input.json 写入后，如果 `--pipeline` 或默认启用：
  1. 调用 `generate_prd()` 产出 PRD + file_blueprint
  2. 调用 `run_pipeline()` 执行 4 个 stages
  3. pipeline PASS → 更新 evidence 为完整、更新 manifest
  4. pipeline BLOCK → 记录失败 stage 和原因
- `--no-pipeline` → 退回到现有 `_dispatch_omx_team()` + `_monitor_omx_team()` 单次 dispatch
- 新 CLI 参数：`--pipeline` (default True), `--no-pipeline`

**Patterns to follow:**
- 现有 `generate_embedded_omx_production_lane()` 的 conditional dispatch 模式

**Test scenarios:**
- Happy path: `--no-pipeline` → 走现有单次 dispatch 路径（backward compat）
- Happy path: 默认 → pipeline 执行，产出 pipeline_state/ 和 review_report.json
- Integration: pipeline PASS → auto-publish source repo 触发

**Verification:**
- 现有 5 个 embedded_omx 测试继续通过（加 `--no-pipeline`）
- 新测试验证 pipeline 路径的 PASS/BLOCK 行为

---

## System-Wide Impact

- **Interaction graph:** gapp.py → prd_generator.py → pipeline_stages.py → stage_gates.py → omx team dispatch
- **Error propagation:** Stage gate 失败 → 重试 3 次 → BLOCK 整个 pipeline → manifest status = BLOCK
- **State lifecycle risks:** Stage 2 worker 可能修改项目后 Stage 3 再修改，需确保不覆盖
- **API surface parity:** `--no-pipeline` 保持 100% backward compat
- **Unchanged invariants:** Market Intelligence、Creative Stage、source_repo publish 逻辑不变

---

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| OMX worker 无法消费长 PRD（500+ 行 brief） | Brief 使用文件路径引用，worker 从文件读取 |
| flutter analyze 在无 SDK 环境失败 | Gate 函数检测 flutter 可用性，不可用时 skip 该 gate |
| Stage 3 polish 后破坏 Stage 2 的编译 | Stage 4 重新验证编译，失败则回退 |
| Worker 重复修改同一文件造成冲突 | 每个 stage 使用独立 team dispatch，不并行修改 |

---

## Sources & References

- autobya 源码分析：`/Users/wangrenzhu/work/autoByA-source-analysis/`
- autobya 产出示例：`/Users/wangrenzhu/work/dristal/`
- 现有 gapp 实现：`skills/flutter-app-generator/gapp.py`
- OMX pipeline runbook：`docs/runbooks/issue-139-omx-pipeline.md`
