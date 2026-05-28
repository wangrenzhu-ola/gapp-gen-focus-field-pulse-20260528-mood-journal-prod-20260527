---
title: feat: 提升 /gapp 默认 UI 质量 — 产物不再像 demo
type: feat
status: active
date: 2026-05-25
origin: https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/9
related_prs: ["#12"]
review_issues: ["#129", "#130", "#131", "#132", "#133", "#134", "#135", "#136"]
---

# feat: 提升 /gapp 默认 UI 质量 — 产物不再像 demo

## Overview

Issue #9 要求 `/gapp` 生成的 Flutter App 从"能跑的 demo"升级为"低风险工具类 MVP，截图看起来像真实产品"。PR #12 已交付第一版 product-tier template、visual acceptance gate 和回归测试，但 document review 发现了若干一致性缺口和设计盲区需要在下一迭代修复。

本需求文档整合原始 Issue #9 目标 + PR #12 已实现部分 + review 发现的 8 个 gap，定义当前需要完成的剩余工作。

---

## Problem Frame

用户验收 SnagPad UK APK 后反馈"界面太素，像 demo"。当前 PR #12 已引入 product-tier template 层，但存在以下残留问题：

1. **DetailPage 硬编码 CRM 标签** — 所有 domain 的详情页都显示 "Customer"、"Next action"、"Follow-up log"，对非 CRM domain 语义错误
2. **Sample data 解析只识别 CRM 模式** — `_resolve_sample_data` 只处理含 customer/next_action 的 item，其余全部 fallback 到 Icons.circle
3. **Visual gate 文档与实现矛盾** — SKILL.md 阈值、代码阈值、PR 描述三者不一致；gate 声称 block merge 但实际 advisory
4. **Smoke test 覆盖有缺口** — 声称 "schema → compile → generate" 但实际跳过了 schema validation 和 Dart compilation
5. **文档描述与实现不一致** — dimension 名称、SVG 生成声明、template 激活条件均与代码不符

---

## Requirements Trace

### R1. DetailPage 标签 domain 化 (fixes #131)

DetailPage 字段标签必须从 `domain.entities[0].fields` 派生，不再硬编码 CRM 术语。

- 当 domain 有 entities 定义时，按 entity fields 顺序渲染标签（snake_case → Title Case）
- 当 domain 无 entities 定义时，使用泛化标签：Item / Details / Notes
- 禁止出现 "Customer"、"Next action"、"Follow-up log" 等 CRM-specific 文案，除非 domain 实际包含对应字段

### R2. Sample data 解析泛化 (fixes #136)

`_resolve_sample_data` 必须处理任意 domain schema 的 sample_data，不限于 CRM 模式。

- 使用 `domain.entities[0].icon` 作为默认图标（如有）
- 对常见字段模式映射图标：severity → Icons.warning, room → Icons.room, value → Icons.attach_money, status → Icons.circle_outlined
- 只在无任何 domain hint 时才 fallback 到 Icons.circle
- 两个回归 AppSpec (uk-snag-list, us-home-inventory) 必须产出 domain-specific 图标而非统一 circle

### R3. Visual acceptance gate 一致性 (fixes #129, #130)

消除 gate 的"三方矛盾"，建立单一事实来源。

- SKILL.md 必须反映代码实际阈值：Score >= 5/6 → PASS, Score 3-4/6 → WARN, Score < 3/6 → FAIL
- 明确当前状态为 **advisory（不 block merge）**，移除所有 "blocks merge on <4/6" 的说法
- visual_check.py 保持 sys.exit(0)（advisory 模式）
- 在 SKILL.md 中记录"过渡到 blocking 的前提条件"：CI runner 有 Flutter SDK + 跨 3+ template 稳定

### R4. Smoke test 覆盖补全 (fixes #134)

自动化测试必须真实覆盖声称的步骤，或准确描述实际覆盖范围。

- 方案 A（推荐）：在 smoke test 中增加 `dart analyze` 对生成的 main.dart 执行静态分析
- 方案 B（最低标准）：修正 test plan 描述为 "generate → visual check (using pre-compiled AppSpecs)"，不再声称覆盖 schema validation 和 compilation
- 如选方案 A，需确认 CI 环境有 Dart SDK 可用

### R5. 文档-代码一致性修复 (fixes #132, #133, #135)

三个文档描述与代码实现不一致的问题需修正：

- **Dimension 名称** (#132)：所有引用 rubric 维度的文档改为实际 check 名或可映射的人类可读名称 (hero_presence → Hero 区域, kpi_density → KPI 卡片密度, domain_items → 领域列表项, visual_layers → 视觉层级, multi_page → 多页面, copy_quality → 文案质量)
- **SVG 声明** (#133)：移除 "generates contextual placeholder SVGs" 描述，改为 "generates contextual markdown briefs and JSON manifests for review assets"
- **Template 激活条件** (#135)：在 SKILL.md / README 中明确记录 product-tier 仅对 list_detail 和 single_tool_utility 模板生效；其他模板收到 visual/domain 字段时 emit warning log

---

## Scope Boundaries

### In Scope

- 修复 PR #12 引入的 8 个已知 gap（上述 R1-R5）
- 确保两个回归 AppSpec 能在修复后产出更合理的 domain-specific 输出
- 文档与代码对齐

### Out of Scope (保持不变)

- 不增加新的 Flutter package 依赖
- 不引入后端、登录、支付或真实图片素材
- 不改变非 product-tier template 的生成逻辑（仅加 warning）
- 不实现 screenshot-based / rendered-output 验证（属于后续迭代）
- 不增加第二种 layout variant（属于后续 design 决策）
- 不改变 visual gate 为 blocking 模式（需等 CI 环境就绪）
- 不实现 runtime 消费 review assets（Issue #9 root cause 2 的完整解决属后续 Story）

---

## Acceptance Criteria

- [ ] `python generate.py examples/appspec.uk-snag-list-compiled.yaml` 产出的 DetailPage 不含 "Customer" / "Next action" / "Follow-up log"
- [ ] uk-snag-list 的列表项图标不全是 Icons.circle，至少有 severity/room 相关的 domain icon
- [ ] us-home-inventory 的列表项图标不全是 Icons.circle
- [ ] SKILL.md 中 Severity Policy 与 visual_check.py 代码完全一致（5/6 PASS, 3-4/6 WARN, <3 FAIL）
- [ ] 代码库中不再有 "blocks merge on <4/6" 的表述
- [ ] `bash tests/test_smoke_product_tier.sh` 通过（如实施方案 A，包含 dart analyze）
- [ ] 所有引用 rubric 维度的文档使用与代码一致的名称
- [ ] 不存在 "placeholder SVGs" 的不实描述
- [ ] 非 product-tier template 收到 visual/domain 字段时产生 warning（不静默忽略）

---

## Deferred / Open Questions

### From 2026-05-25 review

1. **Layout variant 数量**：当前所有 product-tier app 结构相同（hero+KPI+list）。是否需要在后续迭代增加至少一种备选 layout（如 dashboard-focused vs item-browse-focused）？
2. **Visual gate 过渡到 blocking**：具体前提条件是什么？需要几个 template 稳定通过？CI Flutter SDK 何时可用？
3. **Runtime 消费 review assets**：Issue #9 root cause 2 尚未解决。是否需要单独开 Story 跟踪？
4. **scaffold.py vs generate.py 关系**：两者职责重叠，scaffold.py 不感知 product-tier。是否需要统一或明确分工？
5. **AppSpec pages 与生成 tab 的映射**：当前 3-tab 导航忽略 AppSpec pages 定义。后续是否需要让 pages array 驱动 tab 生成？
