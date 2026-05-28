---
title: "fix: 修复 product-tier UI 8 个 review gap"
type: fix
status: active
date: 2026-05-25
origin: docs/brainstorms/2026-05-25-fix-product-tier-ui-gaps.md
---

# fix: 修复 product-tier UI 8 个 review gap

## Summary

承接 Issue #9 第一版交付（PR #12）后 document review 发现的 8 个 gap，按 5 个需求聚类（R1-R5）执行点状修复：DetailPage 标签按 domain entity 派生、`_resolve_sample_data` 对非 CRM 模式产出 domain-specific 图标、Visual Acceptance Gate 三方文档对齐、smoke test 加入 `dart analyze` 真实编译校验、若干文档-代码不一致修正。所有修改不引入新依赖、不改变 AppSpec schema、不改变 visual gate 的 advisory 性质。

---

## Problem Frame

PR #12 已交付 product-tier template + visual gate + 回归测试，但 review 发现：DetailPage 在所有 domain 上都渲染 CRM 标签（Customer/Next action/Follow-up log），sample data 解析只识别 CRM 模式因此两个回归 AppSpec 全部 fallback 到 `Icons.circle`，visual gate 的 PR 描述 / SKILL.md / 代码三方阈值与 blocking 性质相互矛盾，smoke test 声称覆盖 schema validation 与 Dart compilation 但实际跳过。详细背景与原始 issue 列表见 origin（docs/brainstorms/2026-05-25-fix-product-tier-ui-gaps.md）。

---

## Requirements

- R1. DetailPage 字段标签从 `domain.entities[0].fields` 派生（snake_case → Title Case）；无 entities 时使用 `Item / Details / Notes`；不再硬编码 CRM 术语 (fixes #131)
- R2. `_resolve_sample_data` 对任意 domain schema 产出 domain-specific 图标，使用 `domain.entities[0].icon` 作为默认，并按字段名（severity / room / value / status / photo_required / condition）映射图标；只在无任何 domain hint 时 fallback 到 `Icons.circle` (fixes #136)
- R3. Visual gate 三方对齐：SKILL.md 反映代码实际阈值（≥5/6 PASS, 3-4/6 WARN, <3 FAIL），明确 advisory 不 block merge，`visual_check.py` 保持 `sys.exit(0)` (fixes #129, #130)
- R4. Smoke test 增加 `dart analyze` 对生成的 main.dart 执行静态分析，真实校验生成的 Dart 代码可编译 (fixes #134)
- R5. 文档-代码一致性：rubric 维度名称、SVG 描述、product-tier template 激活条件三处需对齐代码事实；非 product-tier template 收到 visual/domain 字段时 stderr emit warning (fixes #132, #133, #135)

**Origin acceptance criteria（来自 origin Acceptance Criteria 章节）：** 9 条 acceptance bullets 全部映射到 R1-R5，下面 Implementation Units 的 Test scenarios 字段会逐条覆盖。

---

## Scope Boundaries

- 不增加 Flutter package 依赖；只用 stdlib + material
- 不改变 AppSpec schema（visual / domain 字段形状保持不变）
- 不改 visual gate 的 advisory 性质（保持 `sys.exit(0)`）
- 不改变非 product-tier template（timer_tracker / quiz_game / form_submit / media_viewer）的生成逻辑，仅追加 warning 日志
- 不实现 screenshot-based 或 rendered-output 视觉验证
- 不增加第二种 layout variant
- 不实现 runtime 消费 review assets（Issue #9 root cause 2 的完整解决）
- 不统一或合并 `scaffold.py` 与 `generate.py`
- 不让 AppSpec `pages` 数组驱动 tab 生成

### Deferred to Follow-Up Work

- Visual gate 从 advisory 过渡到 blocking：等 CI runner 提供 Flutter SDK 且 3+ template 稳定通过后，单独 issue 跟踪
- 第二种 layout variant（dashboard-focused vs item-browse-focused）：后续 design 决策
- Issue #9 root cause 2（runtime 消费 review assets）：单独 Story
- `scaffold.py` 与 `generate.py` 职责合并：后续 refactor

---

## Context & Research

### Relevant Code and Patterns

- `skills/flutter-template-runtime/generate.py:869` — `_resolve_sample_data` 当前实现，CRM 分支识别 `customer + next_action`，其余 fallback 到 `Icons.circle`
- `skills/flutter-template-runtime/generate.py:1170` — `DetailPage` widget，硬编码 `'Customer'`/`'Next action'`/`'Follow-up log'` 标签
- `skills/flutter-template-runtime/generate.py:1286` — `_has_product_tier_fields` 已限定 `list_detail` 与 `single_tool_utility`；目前其他 template 静默忽略 visual/domain
- `skills/flutter-template-runtime/generate.py:1311` — `generate_project` 是 main entry，warning 日志可在 `_has_product_tier_fields` 返回 False 但 visual/domain 存在时 emit
- `skills/flutter-visual-acceptance/visual_check.py:120` — 实际阈值 `score >= 5 → PASS, score >= 3 → WARN, else FAIL`，main 末尾 `sys.exit(0)` 与 advisory 一致
- `skills/flutter-visual-acceptance/SKILL.md:25` — Severity Policy 段当前写 `< 4/6 -> WARN, >= 4/6 -> PASS`，与代码不符
- `skills/flutter-visual-acceptance/SKILL.md:16` — Checks 表已使用人类可读名称（Hero presence / KPI density / …），与代码 check name 一一对应；R5 #132 主要是确保不再引入 PR #12 描述里的错误维度名
- `skills/flutter-review-assets/SKILL.md` — 已正确描述生成 markdown briefs 与 JSON manifest，无 SVG 误述；R5 #133 的修复目标是任何未来文档不再传播 PR #12 描述里的 "placeholder SVGs"
- `tests/test_smoke_product_tier.sh` — 当前流程：load_appspec → `_build_product_main_dart` → 文本断言 + `visual_check.py`，跳过 `flutter create` 与 dart 静态分析
- `examples/appspec.uk-snag-list-compiled.yaml` / `examples/appspec.us-home-inventory-compiled.yaml` — 两个回归 fixture，分别 entities[0]=Snag (icon=warning_amber, fields=title/room/severity/photo_required) 和 Item (icon=inventory_2, fields=name/room/value/photo_required)

### Institutional Learnings

- `docs/analysis/pr12-document-review-handoff.md` — review 输出与 issue #129-#136 的 mapping，是本计划的 issue 来源
- `docs/solutions/integration-issues/gcw-appspec-to-apk-blackbox-acceptance-2026-05-12.md` — product-tier 端到端管线先例

### External References

- 不需要外部研究：所有修复都基于明确的 issue 描述与 PR #12 原代码，模式在 repo 内已成熟。

---

## Key Technical Decisions

- **R1 标签派生策略**：在生成 main.dart 文本时，将 entity fields 通过 Python 端 snake_case → Title Case 转换后嵌入为 const Dart 字段标签列表；不在 runtime Dart 端做反射，保持生成代码静态可读。
- **R2 字段→图标映射**：在 `_resolve_sample_data` 内增加一个小型 dispatch 表（`severity` → `Icons.warning_amber`, `room` → `Icons.room`, `value` → `Icons.attach_money`, `status` → `Icons.circle_outlined`, `photo_required` → `Icons.photo_camera`, `condition` → `Icons.check_circle`）。命中顺序：CRM 分支保留（兼容性）→ entity 字段命中 → entity icon → `Icons.circle`。
- **R3 advisory 性质保留**：不改变 `visual_check.py` 的退出码语义；只对齐 SKILL.md 文案。"过渡到 blocking" 列入 Deferred。
- **R4 选方案 A（`dart analyze`）**：repo 主机已有 Dart SDK 3.11.5，本地与开发者机器都能跑；CI 环境 Dart 可用性留作 implementation-time 验证项。如 CI 缺 SDK，方案 B 文案修订作为后备（在 Open Questions / Deferred 中保留）。
- **R5 #135 warning 实施**：在 `generate_project` 内、`_has_product_tier_fields` 判定为 False 但 `visual` 或 `domain` 至少一个存在时，向 `sys.stderr` 输出固定前缀 `[template-runtime] warning:` 的提示，包含具体 template 名与忽略字段集合；返回 summary 不带 blocker。
- **CRM 分支保留**：R1/R2 的实现保留 PR #12 的 CRM 分支用于真正的 CRM AppSpec，避免回归。新增的 entities 派生分支优先于 generic fallback，但**不**取代显式 CRM 分支。
- **不改 AppSpec schema**：所有改动只读已有字段，schema validator (`flutter-appspec-compiler/validate.py`) 与 `docs/appspec-schema.json` 不改。

---

## Open Questions

### Resolved During Planning

- DetailPage entities 缺失时的标签集合：origin 已规定 `Item / Details / Notes`
- Visual gate 是否切到 blocking：origin 已划入 Deferred；本计划保持 advisory
- R4 方案选择：本计划选 A（`dart analyze`），repo 主机已有 Dart SDK 验证可行
- 是否改 AppSpec schema：不改，所有需求都能基于现有字段实现

### Deferred to Implementation

- **CI 环境 Dart SDK 可用性**：`dart analyze` 加入 smoke test 后，需在 CI 实际跑一次确认；若 CI 无 SDK，需要在 smoke test 中 graceful fallback（检测 `dart` 不存在时跳过并提示，不让 smoke test 假绿）— 实施时如发现 CI 缺 SDK，回退到 origin 方案 B（仅修订描述）
- **Title Case 转换的边界字段**：当 entity fields 含罕见 token（如全大写缩写 `URL`、连续下划线、数字结尾）时的呈现，由实现期 inspect 两个回归 AppSpec 的具体字段验证
- **warning 日志是否计入 generation_summary**：当前不计入；如后续 Story 想机器解析 warning，可再决定

---

## Implementation Units

- U1. **DetailPage 标签 domain 派生**

**Goal:** 让 product-tier 生成的 DetailPage 字段标签反映 AppSpec 当前 domain，而非硬编码 CRM 术语。

**Requirements:** R1 (fixes #131)

**Dependencies:** None

**Files:**
- Modify: `skills/flutter-template-runtime/generate.py`（`_build_product_main_dart` 中 DetailPage 渲染段）
- Test: `tests/test_smoke_product_tier.sh`（断言新增）+ 新增 `tests/test_product_tier_detail_labels.py`（如选 Python pytest）

**Approach:**
- 新增 `_resolve_detail_field_labels(appspec) -> list[tuple[label, key, fallback_text]]`：从 `appspec["domain"]["entities"][0]["fields"]` 读取，对每个 field 做 snake_case → Title Case；若无 entities，返回 `[("Item", "title", "Item"), ("Details", "subtitle", "Details"), ("Notes", "follow_up_note", "No notes recorded")]`
- DetailPage 模板字符串改为基于解析结果生成 `_detailRow(label, value('field_key', fallback))` 列表
- CRM 模式（domain 含 customer + next_action）保留旧标签集合，避免回归
- 派生标签时将 token 拼接 helper 内联：例如 `' '.join(part.capitalize() for part in field.split('_'))`

**Patterns to follow:**
- 现有 `_resolve_kpis` / `_resolve_sample_data` 的"读取 domain → 落到 Dart const"风格
- `_escape_dart_string` 处理标签中可能的撇号

**Test scenarios:**
- Happy path: uk-snag-list AppSpec 生成的 main.dart 中 DetailPage 含 `'Title'`, `'Room'`, `'Severity'`, `'Photo Required'` 标签，不含 `'Customer'`/`'Next action'`/`'Follow-up log'`
- Happy path: us-home-inventory 生成的 main.dart 含 `'Name'`, `'Room'`, `'Value'`, `'Photo Required'`，不含 CRM 标签
- Edge case: `domain.entities` 为空数组的 AppSpec 生成的 main.dart 含 `'Item'`/`'Details'`/`'Notes'` fallback 标签
- Integration: 现有 CRM-pattern 回归（PR #12 测试 fixture，如有）的 main.dart 仍含 `'Customer'`/`'Next action'`/`'Follow-up log'`，不发生回归
- Covers AC: "DetailPage 不含 'Customer' / 'Next action' / 'Follow-up log'"

**Verification:**
- 对两个回归 AppSpec 跑 `_build_product_main_dart`，文本中 `grep -E "Customer|Next action|Follow-up log"` 命中数 = 0
- DetailPage 仍保持 `flutter analyze --no-fatal-infos` 通过（在有 Flutter SDK 的环境下）

---

- U2. **`_resolve_sample_data` 泛化与字段→图标映射**

**Goal:** 让任意 domain 的 sample_data 产出有意义的 domain-specific 图标与副标题，不再让非 CRM AppSpec 整列 `Icons.circle`。

**Requirements:** R2 (fixes #136)

**Dependencies:** None（与 U1 并行可，但建议串行以减少冲突）

**Files:**
- Modify: `skills/flutter-template-runtime/generate.py`（`_resolve_sample_data`）
- Test: `tests/test_smoke_product_tier.sh`（新增图标断言）

**Approach:**
- 新增 module-level constant `FIELD_ICON_MAP`：`{"severity": "Icons.warning_amber", "room": "Icons.room", "value": "Icons.attach_money", "status": "Icons.circle_outlined", "photo_required": "Icons.photo_camera", "condition": "Icons.check_circle"}`
- 新增 `_DART_ICON_PREFIX_MAP` for entity icon：将 `domain.entities[0].icon`（如 `warning_amber`）转为 `Icons.warning_amber`（若已带前缀则不重复加）
- 在 generic fallback 分支（CRM 不命中时），按以下顺序选 icon：
  1. 字段命中 `FIELD_ICON_MAP`（按 item.keys() 第一个命中的字段）
  2. `entities[0].icon`（已存在则用 entity icon）
  3. `Icons.circle`（最终 fallback）
- 副标题构造：保持 PR #12 的"前两个非 title 字段连接"逻辑，但用 ` · ` 分隔已结构化（保持与 CRM 分支视觉一致）

**Patterns to follow:**
- `_resolve_color` 的 "domain → category default → hard fallback" 三级 fallback 风格
- `CATEGORY_SAMPLE_DATA_DEFAULTS` 字段名习惯

**Test scenarios:**
- Happy path: uk-snag-list 生成的 list items 含 `Icons.warning_amber` 或 `Icons.room`（来自 severity/room 字段命中），且至少 2 个 item icon 不是 `Icons.circle`
- Happy path: us-home-inventory 生成的 list items 含 `Icons.attach_money`（value 字段）或 entity icon `Icons.inventory_2`，icon 全为 `Icons.circle` 的回归不再出现
- Edge case: 自定义 AppSpec entities=[{name=Foo, icon=star, fields=[title, foo_field]}] sample_data=[{title:..., foo_field:...}]，生成结果 icon 为 `Icons.star`（entity 默认）而非 `Icons.circle`
- Edge case: entities 缺失 + 无字段命中 + 无 entity icon → 仍为 `Icons.circle`（最终 fallback 不破坏）
- Integration: CRM 分支输入（含 customer + next_action 的 sample_data）icon 仍为 `Icons.groups`，无回归
- Covers AC: "uk-snag-list 列表项图标不全是 Icons.circle，至少有 severity/room 相关的 domain icon"
- Covers AC: "us-home-inventory 列表项图标不全是 Icons.circle"

**Verification:**
- 对两个回归 AppSpec 跑 `_resolve_sample_data`，所有返回项 icon 不全相等
- 对应生成的 main.dart 文本中 `Icons.circle` 出现次数 ≤ 1（`leading: CircleAvatar` 内可能误命中，需精确匹配 `'icon': Icons.circle`）

---

- U3. **Visual Acceptance Gate 三方文档对齐**

**Goal:** 消除 SKILL.md 与 `visual_check.py` 之间的阈值不一致与 advisory/blocking 表述矛盾，建立单一事实来源。

**Requirements:** R3 (fixes #129, #130)

**Dependencies:** None

**Files:**
- Modify: `skills/flutter-visual-acceptance/SKILL.md`
- Modify: `README.md`（如有 visual gate 相关章节，需 grep 后决定）

**Approach:**
- SKILL.md "Severity Policy" 段重写为：
  - `Score >= 5/6 → PASS`
  - `Score 3-4/6 → WARN`
  - `Score < 3/6 → FAIL`
  - 当前是 advisory 模式（`sys.exit(0)`），不 block merge
  - 列出"过渡到 blocking 的前提条件"：CI runner 装备 Flutter SDK + 3+ template 稳定通过
- 全 repo grep `blocks merge`/`<4/6`/`< 4/6`/`>= 4/6` 表述并清理（origin 已确认存量两处）
- `visual_check.py` 不改（保持 `sys.exit(0)`）

**Patterns to follow:**
- 保持 SKILL.md 现有 `# Flutter Visual Acceptance (P6)` 结构与 markdown 风格

**Test scenarios:**
- Test expectation: none — 纯文档对齐，无运行时行为变化；通过 review checklist 验证：(a) SKILL.md 阈值与 `visual_check.py` 一致；(b) `git grep -E 'blocks merge|<4/6'` 命中数 = 0；(c) SKILL.md 明确写 advisory
- Covers AC: "SKILL.md 中 Severity Policy 与 visual_check.py 代码完全一致"
- Covers AC: "代码库中不再有 'blocks merge on <4/6' 的表述"

**Verification:**
- `git grep -nE "(blocks merge|<\s*4/6|>=\s*4/6)" -- skills/ docs/ README.md` 命中数 = 0
- SKILL.md 中 Severity Policy 章节与 `visual_check.py:120-128` 字面一致

---

- U4. **Smoke test 加入 `dart analyze`**

**Goal:** smoke test 真实校验生成的 Dart 代码可静态分析通过，消除"自我验证循环"。

**Requirements:** R4 (fixes #134)

**Dependencies:** U1, U2（避免在 main.dart 还含错误标签或图标实现时跑 dart analyze 报无关误差）

**Files:**
- Modify: `tests/test_smoke_product_tier.sh`

**Approach:**
- 在生成 main.dart 后，新增一个最小化 Dart project 包装（pubspec.yaml + lib/main.dart）放到 `$OUTPUT_DIR/${APPSPEC_NAME}_proj/`
- pubspec.yaml 用最小可分析配置：`name: smoke_check`, `environment: { sdk: '>=3.0.0 <4.0.0' }`, `dependencies: { flutter: { sdk: flutter } }`，`dev_dependencies: { flutter_lints: ^3.0.0 }`
- 运行 `dart analyze lib/main.dart` 或 `flutter analyze --no-fatal-infos`（preferred），返回非 0 → smoke test FAIL
- **CI fallback**：脚本开头探测 `command -v dart` 与 `command -v flutter`；若两者都缺，输出 `[SKIP] dart analyze: SDK not present` 并 PASS（不让 smoke test 假绿，但允许 CI 尚未配 Dart 时不阻塞 merge）— 这与 R3 advisory 立场一致
- 总结输出包含 `dart analyze: PASS/SKIP/FAIL` 项

**Execution note:** 实施前在本机跑一次 dart analyze 验证 main.dart 可干净通过；若已有 deprecation warning（如 `Color.withOpacity`），先决定是 warning-acceptable 还是先在生成器里替换（建议 warning-acceptable，用 `--no-fatal-warnings` 控制）。

**Patterns to follow:**
- `tests/test_smoke_template_runtime.sh` 现有 dart 工具调用风格（如有）
- `tests/test_smoke_product_tier.sh` 当前 PASS/FAIL 计数体例

**Test scenarios:**
- Happy path: 在 dart 可用环境下跑 smoke，两个回归 AppSpec 生成的 main.dart 都通过 `dart analyze`
- Edge case: dart 不可用（`PATH` 中无 `dart`），smoke test 输出 SKIP 标记并整体 PASS（不假绿）
- Error path: 故意在生成器里塞入语法错误（mock），dart analyze 返回非 0，smoke test 整体 FAIL
- Integration: smoke test 总耗时 < 60s（避免 CI 超时回归）
- Covers AC: "`bash tests/test_smoke_product_tier.sh` 通过（如实施方案 A，包含 dart analyze）"

**Verification:**
- 本机 `bash tests/test_smoke_product_tier.sh` 退出码 0 且输出含 `dart analyze: PASS`（dart 可用时）或 `SKIP`（dart 不可用时）
- 实施期需在 CI runner 上确认 dart 是否可用，若不可用，记录到 PR 描述并保留 SKIP 路径（不退回到方案 B）

---

- U5. **非 product-tier template 收到 visual/domain 字段时 emit warning**

**Goal:** 让 timer_tracker / quiz_game / form_submit / media_viewer 在 AppSpec 含 visual/domain 字段时，stderr 输出明确 warning，而非静默忽略。

**Requirements:** R5 (#135)

**Dependencies:** None

**Files:**
- Modify: `skills/flutter-template-runtime/generate.py`（`generate_project`）
- Modify: `skills/flutter-template-runtime/SKILL.md`（明确 product-tier 仅 list_detail / single_tool_utility）
- Modify: `README.md`（如顶层提及 product-tier 触发条件）

**Approach:**
- 在 `generate_project` 中，紧邻 `_has_product_tier_fields(appspec)` 调用处增加检测：若返回 False 且 (`appspec.get("visual")` 或 `appspec.get("domain")` 至少一个为 truthy)，向 `sys.stderr` print：`[template-runtime] warning: template={template} ignores visual/domain fields; product-tier only activates for list_detail and single_tool_utility`
- SKILL.md "Supported Templates" 段下方新增 "Product-tier activation" 段：明确规则
- 不改 generation_summary（origin 未要求）
- 不抛 exception，不影响生成流程

**Patterns to follow:**
- 现有 `print(f"[template-runtime] ...", file=sys.stderr)` 日志风格

**Test scenarios:**
- Happy path: timer_tracker AppSpec 加上 `visual: {primary_color: "#FF0000"}` 跑 generate，stderr 含 `warning: template=timer_tracker ignores visual/domain`，stdout 不含 warning，退出码 0
- Happy path: list_detail AppSpec 含 visual/domain，无 warning（产品流路径）
- Edge case: 任一非 product-tier template + 既无 visual 也无 domain → 无 warning
- Edge case: list_detail + 既无 visual 也无 domain → 无 warning（fallback 到 generic generate_list_detail，预期路径）
- Covers AC: "非 product-tier template 收到 visual/domain 字段时产生 warning（不静默忽略）"

**Verification:**
- 手动构造 timer_tracker + visual AppSpec，运行 `python3 skills/flutter-template-runtime/generate.py ... 2>&1 1>/dev/null | grep "warning"` 命中
- SKILL.md 中能 grep 到 "Product-tier activation" 章节

---

- U6. **文档-代码一致性扫除（rubric 维度 + SVG 描述）**

**Goal:** 确保 repo 内任何活跃文档不传播 PR #12 描述的错误 rubric 维度名 (`layout, nav, typography, color, assets, UX`) 与 "placeholder SVGs" 不实陈述。

**Requirements:** R5 (#132, #133)

**Dependencies:** U3（与 U3 同属文档层修复，建议合并 review 但作为独立提交以保留 issue 追踪）

**Files:**
- Modify: 视 grep 结果而定。当前 `git grep` 显示这两处错误描述只在 `docs/brainstorms/` 与 `docs/analysis/pr12-document-review-handoff.md` 中（均为历史档案，不应改），repo 主代码与 SKILL.md 已正确。本 unit 主要是**确认无遗漏**并在 SKILL.md 中**显式记录正确表述**以防未来文档误抄。
- Modify: `skills/flutter-visual-acceptance/SKILL.md`（在 Checks 表附近新增一行注释："Dimension names are the 6 listed above; do not refer to (layout, nav, typography, color, assets, UX) — that wording was an early draft"）
- Modify: `skills/flutter-review-assets/SKILL.md`（在 Outputs 段附近确认表述为 "markdown briefs and JSON manifests"，无 SVG 表述）

**Approach:**
- 实施期 grep 全 repo（排除 `docs/brainstorms/`、`docs/analysis/`、`.worktrees/`）以下 pattern：`(layout, nav, typography|placeholder SVG|contextual placeholder|generates.*\.svg)`
- 对每处命中决策：是否历史档案？若是 → 不改；若是活跃 SKILL/README/代码注释 → 替换为正确表述
- SKILL 文档中新增 anti-pattern 提示，避免下次复制 PR 描述时再引入

**Patterns to follow:**
- `flutter-visual-acceptance/SKILL.md` 现有 Checks 表

**Test scenarios:**
- Test expectation: none — 纯文档审查；通过 grep 验证：`git grep -E "(layout, nav, typography|placeholder SVG|contextual placeholder)" -- ':!docs/brainstorms' ':!docs/analysis' ':!.worktrees'` 命中数 = 0
- Covers AC: "所有引用 rubric 维度的文档使用与代码一致的名称"
- Covers AC: "不存在 'placeholder SVGs' 的不实描述"

**Verification:**
- 上述 grep 命令命中数 = 0
- SKILL.md 中能找到正确维度名称（hero presence / KPI density / domain items / visual layers / multi-page / copy quality）

---

## System-Wide Impact

- **Interaction graph:** 改动局限在三个 skill 内部：`flutter-template-runtime/generate.py`（U1, U2, U5）、`flutter-visual-acceptance/SKILL.md`（U3, U6）、`tests/test_smoke_product_tier.sh`（U4）。`gapp` 顶层 orchestrator 与下游 P3-P5 skill 不受影响。
- **Error propagation:** U5 warning 走 stderr，不抛异常，不进 generation_summary 的 `blocker`；U4 dart analyze 失败 → smoke test 退出码非 0；U1/U2 本身不引入新失败路径。
- **State lifecycle risks:** 无持久化或缓存；所有改动是纯代码生成期变换。
- **API surface parity:** AppSpec schema 不变，对 `flutter-appspec-compiler` 与下游 `flutter-review-assets`/`flutter-apk-builder` 的输入契约无影响。生成的 main.dart Dart 类结构（`MyApp` / `MainShell` / `HomeTab` / `ListTab` / `DetailPage` / `SettingsTab`）保持稳定，外层 widget test (`widget_test.dart`) 不受影响。
- **Integration coverage:** U4 提供真实 dart 静态分析覆盖；U1+U2 通过 smoke test 文本断言验证；U5 通过 stderr 抓取断言。
- **Unchanged invariants:** AppSpec schema、CRM 分支行为、visual gate exit code、generation_summary 字段集合、其他 5 个 template 的生成逻辑全部保持不变。

---

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| U4 在 CI 上 dart 缺失导致 smoke test 假绿或假红 | 脚本带 SDK 探测分支，缺失时 SKIP 并显式打 SKIP 标签；PR 描述记录 CI 状态；列入 Deferred 复查项 |
| U1 Title Case 转换对罕见字段（缩写/数字/连续下划线）呈现劣化 | 实施期用两个回归 AppSpec 字段做 sanity 检查；如出现劣化，加 1-2 行规则补丁，不引入完整 lib |
| U2 字段→图标 dispatch 与现有 CRM 分支顺序冲突，导致 CRM AppSpec 回归 | 显式保留 CRM 分支为最高优先级；实施期对 PR #12 fixture（如 CRM-pattern AppSpec）跑回归对比 |
| U5 warning 在 `gapp` orchestrator 日志被淹没，用户察觉不到 | warning 用固定前缀 `[template-runtime] warning:`，便于 `gapp` 顶层日志聚合时 grep；不打算在 gapp_manifest 中记录（属下次迭代）|
| U6 grep 漏检（如表述变体），错误描述被未来文档复制 | SKILL.md 新增 anti-pattern 注释作为锚点；review 期人工再扫一遍 |
| `Color.withOpacity` 在 Flutter 3.27+ deprecated 触发 dart analyze warning，使 U4 误红 | dart analyze 加 `--no-fatal-warnings` 或 `--no-fatal-infos`；若想清理 deprecation，单独 follow-up issue |

---

## Documentation / Operational Notes

- 不需要新建文档；所有改动落在已有 SKILL.md。
- PR 描述需引用本 plan 文件并列出修复的 issue 编号 (#129, #130, #131, #132, #133, #134, #135, #136)，以便 GitHub 自动 close。
- 不需要 feature flag 或灰度：改动是 pure-code-gen 修复，不影响存量已生成的 Flutter project。
- Rollout：单 PR 合并即生效；下一次 `/gapp` 调用即产出新行为。

---

## Sources & References

- **Origin document:** [docs/brainstorms/2026-05-25-fix-product-tier-ui-gaps.md](docs/brainstorms/2026-05-25-fix-product-tier-ui-gaps.md)
- **PR #12 review handoff:** [docs/analysis/pr12-document-review-handoff.md](docs/analysis/pr12-document-review-handoff.md)
- Related issues: #9 (parent), #129, #130, #131, #132, #133, #134, #135, #136
- Related code: `skills/flutter-template-runtime/generate.py`, `skills/flutter-visual-acceptance/visual_check.py`, `skills/flutter-visual-acceptance/SKILL.md`, `tests/test_smoke_product_tier.sh`
