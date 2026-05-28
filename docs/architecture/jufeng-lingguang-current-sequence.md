# 巨风灵光产 App 时序图

> 当前版本修正 issue 139 的外部 handoff 假设：生产产包/手机端截图 intent 不再要求操作员手动理解 OMX。`/gapp`/`gapp generate` 拥有 orchestration envelope（brief、feature inventory、OMX run/ledger、expected phases、package_quality_verdict）；OMX 是内嵌交付团队，负责 Story decomposition、team worker implementation、Story/Integration UltraQA 和包/截图 evidence。
>
> 旧的 `gapp goal` / `gapp route` / `gapp queue …` / `gapp board` 对标准 legacy 请求仍 fail-closed；但生产 intent（`产包`、`手机端截图`、`preview package`、`runtime screenshot` 等）会进入 gapp-owned embedded OMX production lane，而不是打印 raw OMX 手工命令。

## 读图边界

- **多 Story App Factory 主路径 = gapp-owned OMX production lane**：`/gapp`/`gapp generate` 先写 orchestration envelope 与 fail-closed `package_quality_verdict.json`，再以 OMX 作为内嵌交付团队执行 ralplan/ultragoal/team/ultraqa。完整 operator runbook：`docs/runbooks/issue-139-omx-pipeline.md`。
- **`/gapp` 在 OMX 流水线里的角色**：负责 intent classification、brief、feature inventory、OMX run/ledger refs、expected phases 与 package-quality truth boundary；同一份 AppSpec 的 handoff helpers 仍保持只读 + 确定性，可用于调试。
- **`gapp generate` 双 lane**：生产 intent 进入 embedded OMX production lane，缺 Story/team/UltraQA/包/截图 evidence 必须 BLOCK；非生产/诊断 intent 才走 legacy local AppSpec → Flutter → review assets → APK path。
- **不声称的范围**：本仓库链路不声称 App Store 提交、外部分发签名或商店真实上线完成；OMX 也不在本仓库内自建 dispatcher。

## OMX 流水线总览（多 Story App Factory）

```mermaid
sequenceDiagram
    autonumber
    actor Operator as 操作员
    participant Repo as 主仓 worktree
    participant Gapp as bin/gapp
    participant FS as 仓库文件系统
    participant Omx as omx CLI
    participant OmxFS as .omx/ultragoal/
    participant Team as omx team workers
    participant PR as GitHub PR

    %% Phase 1: hand-off 准备
    Operator->>Repo: git checkout 干净基线 + 落 appspec.yaml
    Operator->>Gapp: gapp brief appspec.yaml --issue ISSUE_URL
    Gapp->>FS: load_appspec_any - gapp.py L2504
    Gapp->>FS: render_brief_markdown 5段
    Gapp->>OmxFS: 写 .omx/ultragoal/brief.md
    Operator->>Gapp: gapp feature-inventory appspec.yaml
    Gapp->>FS: derive_feature_inventory - gapp.py L2694
    Note over Gapp,FS: 7 类 feature: page / flow / data_model /<br/>permission / metadata / assets / acceptance<br/>id = sha256(appspec_ref) 前 6 hex
    Gapp->>FS: 写 feature_inventory.json
    Operator->>Repo: git commit feature_inventory.json

    %% Phase 2: ralplan 拆 Story
    Operator->>Omx: omx ralplan --brief .omx/ultragoal/brief.md
    Omx->>OmxFS: brief 切成 N 个 Story
    Note over Omx,OmxFS: 操作员核对:<br/>1. feature_id 在 inventory 内<br/>2. Story 数约等于非 metadata/assets 的 feature 数<br/>3. depends_on 无环

    %% Phase 3: ultragoal 落账
    Operator->>Omx: omx ultragoal create-goals --brief-file brief.md
    Omx->>OmxFS: 写 goals.json (G001 / G002 ...)
    Omx->>OmxFS: 写 ledger.jsonl
    Note over Omx,OmxFS: ultragoal 是本 issue 唯一事实账本

    %% Phase 4: omx team 并行实施
    loop 每个 ready 的 goal G00X
        Operator->>Team: omx team N:executor Story_G00X
        Note over Team: N 视复杂度:<br/>1:executor 单功能<br/>3:executor 多 page/flow<br/>4:executor 含设计意图
        Team->>Repo: worktree 隔离实施
        Team->>OmxFS: artifact 留 .omx/
        Team-->>Operator: omx team status 报终态
    end

    %% Phase 5: ultraqa Story 级
    loop 每个完成的 G00X
        Operator->>Omx: omx ultraqa --story G00X
        Omx->>FS: 读 feature_inventory.json
        Omx->>OmxFS: 比对 acceptance_evidence
        Omx-->>Operator: PASS 或 BLOCK
        alt PASS
            Operator->>Omx: ultragoal checkpoint --status complete
        else BLOCK
            Operator->>Omx: ultragoal checkpoint --status blocked
            Operator->>Team: omx team resume
            Note over Operator,Team: 闭环 3 次仍 BLOCK 则升级人工
        end
    end

    %% Phase 6: ultraqa 集成级
    Operator->>Omx: omx ultraqa --integration
    Omx->>FS: 跨 Story 端到端核对
    Omx-->>Operator: PASS 或 BLOCK
    alt local BLOCK
        Note over Operator: 退到 Phase 5 对应 Story
    else global BLOCK
        Note over Operator: 回到 Phase 2 ralplan steer
    end

    %% Phase 7: 入库 + 关闭
    Operator->>PR: 每 Story 一 PR
    Operator->>FS: 写 docs/closeout/issue-N-summary.md
    Operator->>PR: 关闭 issue
```

## `gapp generate` 单文件 MVP 诊断 lane

> 工程兼容入口，**不被** OMX 主路径调用。仅在工程师手动直跑或想从单条 AppSpec 验证 `flutter-template-runtime` / `flutter-apk-builder` / `flutter-blackbox-acceptance` 链路时使用。

```mermaid
sequenceDiagram
    autonumber
    participant Engineer as 工程师
    participant Gapp as bin/gapp generate
    participant Compiler as flutter-appspec-compiler
    participant Generator as flutter-template-runtime
    participant Assets as flutter-review-assets
    participant Contract as feature_contract
    participant APK as flutter-apk-builder
    participant iOSBuild as iOS simulator build
    participant Accept as flutter-blackbox-acceptance
    participant Source as source_repo

    Engineer->>Gapp: gapp generate INTENT --platform android --slug S
    Gapp->>Gapp: 初始化 outputs/SLUG/ + gapp_manifest.json

    %% P0 市场 / 创意 / 原型 / 包档案
    Gapp->>Gapp: write_market_intelligence_artifacts
    Gapp->>Gapp: write_creative_stage_artifacts
    Gapp->>Gapp: write_prototype_design_stage (OpenDesign)
    Gapp->>Gapp: write_package_profile_and_evidence_pack

    %% P1 AppSpec
    Gapp->>Compiler: compile intent to appspec.yaml
    Compiler-->>Gapp: appspec + topic_strategy_gate
    Gapp->>Gapp: 校验通过则继续, 否则 manifest.blocked

    %% P2 Flutter 项目
    Gapp->>Generator: generate appspec to Flutter project
    Generator-->>Gapp: generated/ + flutter_analyze result
    Gapp->>Gapp: analyze fail = PipelineError

    %% P3 提审素材 + QA / Compliance Gate
    Gapp->>Assets: generate_assets
    Assets-->>Gapp: manifest + screenshots + qa_report + compliance_report
    Gapp->>Gapp: QA Gate pass/block
    Gapp->>Gapp: Compliance Gate pass/block

    %% P3b 功能契约
    Gapp->>Contract: build feature_inventory + acceptance_plan
    Contract-->>Gapp: feature_inventory.json + feature_acceptance_plan.json
    Gapp->>Gapp: blocked_features check (exit 2 if blocked)

    %% P4 构建
    alt platform includes android
        Gapp->>APK: build_apk
        APK-->>Gapp: app-release.apk + build_metadata + slim delivery zip
    end
    alt platform includes ios
        Gapp->>iOSBuild: unsigned simulator build
        iOSBuild-->>Gapp: .app bundle + build_metadata.json
    end

    %% P5 验收
    alt acceptance enabled and APK exists
        Gapp->>Accept: black-box acceptance
        Accept-->>Gapp: acceptance_report.json + screenshots
    end
    alt iOS build exists
        Gapp->>Accept: iOS simulator acceptance
        Accept-->>Gapp: ios_acceptance_report + ios_feature_acceptance_report
    end

    %% 内部多层质量门禁
    Gapp->>Gapp: Story158 acceptance_report.md
    Gapp->>Gapp: story223_package_gates.json (4 sub-gates)
    Gapp->>Gapp: package_quality_verdict.json (8 named checks)
    Gapp->>Gapp: rework_records.json
    Gapp->>Gapp: product_readiness_report md+json
    Gapp->>Gapp: product_report md+json

    %% P6 源码交付（可选）
    alt source-repo enabled
        Gapp->>Source: publish_source_repo
        Source-->>Gapp: source_repo_ref + clone readback
    end

    Gapp->>Gapp: 写最终 gapp_manifest.json pass/blocked/fail
    Gapp-->>Engineer: outputs/SLUG/ + manifest
```

## `bin/gapp` 命令矩阵

| 子命令 | 状态 | 行为 | 入口函数 |
|--------|------|------|----------|
| `gapp brief <appspec>` | ✅ active | 渲染 ralplan 5 段 brief 到 `.omx/ultragoal/brief.md` | `brief` (gapp.py:2638) |
| `gapp feature-inventory <appspec>` | ✅ active | 派生 `feature_inventory.json`（确定性、可校验） | `feature_inventory` (gapp.py:2826) |
| `gapp generate <intent>` | ✅ active | 单文件 MVP 诊断/兼容 lane（P0–P6） | `generate` (gapp.py:3854) |
| `gapp review <repo>` | ✅ active | SG-7 source-repo LearningLoop 评审 | `review_source_repo` |
| `gapp batch` | ✅ active | Story #173 批量 throughput 测试 | `batch_queue` |
| `gapp goal` / `gapp route` / `<自然语言>` | ⛔ refused | 抛 `OMX_PIPELINE_REDIRECT`，提示走 OMX | `refuse_legacy_app_factory` |
| `gapp queue submit / list / status / cancel / run-next / launch-worker / sync-worker` | ⛔ refused | 同上 | `refuse_legacy_app_factory` |
| `gapp board` | ⛔ refused | 同上 | `refuse_legacy_app_factory` |
| 不带子命令 | print_help → exit 2 | `main()` 不再隐式插入 `goal` | `main` (gapp.py:4863) |

## hand-off 产物事实源

| 文件 | 位置 | 作用 | 入 git？ |
|------|------|------|----------|
| `.omx/ultragoal/brief.md` | 仓库根 `.omx/`（默认 `.gitignore`） | ralplan 输入 | ❌ |
| `feature_inventory.json` | 仓库根 | ralplan/ultraqa 共用的稳定 feature 索引 | ✅ |
| `examples/appspec.<slug>.yaml` 或 `appspec.json` | 仓库内 | brief / feature-inventory 的输入 | ✅ |
| `.omx/ultragoal/goals.json` | `.omx/` | ultragoal Story 账本 | ❌ |
| `.omx/ultragoal/ledger.jsonl` | `.omx/` | ultragoal 事件流 | ❌ |
| `docs/closeout/issue-<N>-summary.md` | 仓库内 | 5 字段 closeout（`issue_id` / `story_count` / `fix_loop_count` / `final_verdict` / `primary_pr_url`） | ✅ |
| `outputs/<slug>/gapp_manifest.json` | 仓库内（默认 `.gitignore`） | `gapp generate` 单文件 lane 的 manifest | ❌ |

## feature_inventory.json schema 要点

`docs/feature-inventory-schema.json`（draft-07）：

- 顶层是数组，每条 feature 必须含 `feature_id` / `name` / `class` / `acceptance_criteria` / `appspec_refs` / `depends_on` 六个键（`additionalProperties=false`）。
- `feature_id` 形如 `F-(PG|FL|DM|PM|MD|AS|AC)-[0-9A-F]{6}`，由 sha256(`appspec_refs[0]`) 前 6 hex 派生 — 同一 AppSpec 字节一致。
- `class` 7 类：`page` / `flow` / `data_model` / `permission` / `metadata` / `assets` / `acceptance`。
- `appspec_refs[i]` 是 RFC 6901 风格的 JSON Pointer（如 `/pages/0` / `/flows/2`）。
- `depends_on[]` 是同 schema 的 feature_id；无环由操作员手动核对（runbook §3 检查项）。

## ralplan/ultraqa 缺独立子命令时的回退

`omx ralplan` 与 `omx ultraqa` 在某些 OMX 版本里是 `omx team` 中的角色提示而非独立子命令，runbook §3 / §6 / §7 给出了 `omx team N:planner` / `omx team 1:reviewer` 的回退写法。**不要在本仓库内自建 dispatcher 替代 OMX**——这是 R6 / R7 的硬约束（runbook §9 FAQ）。

## 代码事实源

- `skills/flutter-app-generator/gapp.py`
  - `OMX_PIPELINE_REDIRECT` (L2497) + `refuse_legacy_app_factory()` (L2839)：硬封禁旧 dispatch 表面。
  - `load_appspec_any()` (L2504)：JSON / YAML 通用 AppSpec 加载 + 必填字段校验。
  - `render_brief_markdown()` (L2540) + `brief()` (L2638)：5 段 Intent/Constraints/Acceptance/Out-of-Scope/Lineage 渲染；缺 `user_value` / 空 `acceptance` 仅 warning，不阻断。
  - `_FEATURE_CLASS_PREFIX` (L2663) + `_feature_id()` (L2674) + `derive_feature_inventory()` (L2694) + `feature_inventory()` (L2826)：7 类 feature，sha256 派生稳定 id。
  - `generate()` (L3854)：单文件 MVP 诊断 lane（P0–P6）。
  - `build_parser()` (L4645) + `main()` (L4863)：8 个 legacy 子命令 `set_defaults(func=refuse_legacy_app_factory)`；`main()` 不带子命令时走 `parser.print_help()` 退 2，**未知首参不再隐式改写为 `goal`**。
- `docs/runbooks/issue-139-omx-pipeline.md`：OMX 操作 runbook（§1–§9 + 关闭口径自检）。
- `docs/feature-inventory-schema.json`：feature_inventory.json 的 draft-07 schema。
- `docs/closeout/_template.md` / `docs/closeout/issue-139-summary.md`：closeout 模板与 #139 自闭环。
- `tests/test_gapp_brief.py` / `tests/test_gapp_feature_inventory.py` / `tests/test_gapp_app_factory_refuse.py`：契约测试覆盖 brief、feature-inventory、refuse 三条入口。

## 退役历史（仅供考古）

下列代码路径在 218c242–e503f00 期间是产 App 主路径，#140 后**全部下线**：

- `route_goal_mode()` / Goal Mode runtime materialize-app-factory / record_goal_lane_job / launch_worker / sync_worker
- `gapp_queue.py` 的 9 项 `gate_evidence` + 5 项 `REQUIRED_WORKER_EVIDENCE`
- `gapp_gcw_worker.py` bundled worker 的 5 份 readback
- `package_builder_lane.json` / `canonical_production_chain.json` / `package_quality_verdict.json` / `story_execution_queue.json` 等 Goal Mode 事实源

这些代码文件目前仍在 repo 内（`gapp.py` 4883 行包含 `route_goal_mode`、`generate` 两个大函数；`gapp_queue.py` / `gapp_gcw_worker.py` / `goal_mode_runtime.py` 也都还在），但产 App 主路径不再通过它们。`build_parser()` 中保留 `goal` 参数仅为命令行兼容性，运行立即重定向到 OMX。
