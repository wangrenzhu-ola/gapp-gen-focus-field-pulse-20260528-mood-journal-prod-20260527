# PR #127 Code Review Findings — Unify gapp production package lane

**PR**: https://github.com/wangrenzhu-ola/automated-flutter-app-generator/pull/127
**Branch**: `codex/unify-gapp-production-flow`
**Review Date**: 2026-05-25
**Verdict**: 建议修复 P1 问题后再合并

---

## P1 — Must Fix Before Merge

### P1-1: 升级迁移缺口 — 旧 job/worker 升级后永久 blocked

- **File**: `skills/flutter-app-generator/gapp_queue.py` L36-42, L997-1003
- **Category**: backward-compatibility
- **Description**: `REQUIRED_WORKER_EVIDENCE` 新增 `package_builder_lane`，但没有迁移垫片。升级前已创建的 job（worker readback 不含此 key）在 `sync_worker` 时被判 blocked 且无恢复路径。`compute_progress` 也因 GATE_ORDER 新增一项导致已完成 job 百分比退化。
- **Impact**: 所有在途 job + 任何被重新 sync 的已完成 job 将永久 blocked。
- **Suggested Fix**: 增加 schema_version 探测：若 readback 缺少 `evidence_refs.package_builder_lane` 且 schema_version 早于本次变更，则从 `black_box_evidence` 合成 lane evidence（两者当前用同一输入）。或在 per-job schema_version 基础上按版本 gate 新要求。

---

### P1-2: 参数注入 — 用户 intent 作为 positional 放在 flags 之前

- **File**: `skills/flutter-app-generator/gapp_queue.py` L361-403
- **Category**: security / abuse-case
- **Description**: `build_package_builder_lane_contract` 中 `command = [..., 'generate', intent, '--platform', ...]`。虽然 subprocess argv 模式不会 shell 注入，但 contract JSON 被下游工具/人工拷贝到 shell 时，intent 中嵌入的 `--source-repo-public` 等 flag 会被 argparse 解析为真实选项。
- **Impact**: 操作员复制 recorded command 到终端时可能无意中激活危险 flag（如 `--source-repo-public`）。
- **Suggested Fix**: 在 intent 前插入 `'--'` 分隔符：`command = [..., 'generate', '--platform', platform, ..., '--', intent]`。

---

### P1-3: 核心新函数 `build_package_builder_lane_contract()` 零测试覆盖

- **File**: `skills/flutter-app-generator/gapp_queue.py` L361-403
- **Category**: test-coverage
- **Description**: 5 个条件分支（ios_simulator_target / acceptance+emulator / allow_blocked / advisory）无任何用例直接测试。现有测试仅通过 `is_file()` 断言文件存在，从不检查 `command` 列表内容。
- **Impact**: 参数拼错、默认值翻转、分支吞掉等回归不会被捕获。
- **Suggested Fix**: 新增参数化纯函数单测，覆盖以下矩阵：
  1. 默认 options(None) → command 包含 `--platform both --acceptance --json`
  2. platform=ios + ios_simulator_target → 含 `--ios-simulator-target`
  3. acceptance_required=False → 不含 `--acceptance` 和 `--emulator`
  4. allow_blocked_acceptance=True → 含 `--allow-blocked-acceptance`
  5. advisory_package_readiness_gates=True → 含对应 flag
  6. 返回字典 schema 字段正确

---

### P1-4: 新 gate `package_builder_lane` 的 sad-path 无测试

- **File**: `skills/flutter-app-generator/gapp_queue.py` L1061-1067
- **Category**: test-coverage
- **Description**: 没有任何用例构造 "其它证据 pass、但 package_builder_lane blocked" 的场景来验证返回的 blocker 字符串。
- **Impact**: 删除或写错此 gate 不会被测试捕获。
- **Suggested Fix**: 新增 sync-worker 集成用例：除 package_builder_lane.json 外其它证据都写 pass，package_builder_lane 写 `{"status": "blocked", "verdict": "blocked"}`，断言 sync-worker 退出码=2 且 blocker 包含 `'package_builder_lane'`。

---

## P2 — Should Fix

### P2-1: 重复信号 — package_builder_lane 与 black_box_evidence 100% 关联

- **File**: `skills/flutter-app-generator/gapp_gcw_worker.py` L108-177
- **Category**: design / composition
- **Description**: 两份 evidence 都用同一个 `black_box_ok` 布尔值打标。新 gate 无法独立捕获任何 `gapp generate` 特有的失败场景。recorded `command` 是 dead metadata，从未被执行。
- **Suggested Fix**: 为 lane 计算独立谓词（如基于 `package_quality.get('verdict') == 'pass'`），或明确注释这是有意别名并 extract 共用 helper。

---

### P2-2: verdict/status 分歧可被利用绕过 gate

- **File**: `skills/flutter-app-generator/gapp_queue.py` L1064-1071
- **Category**: correctness
- **Description**: `verdict or status` 短路逻辑意味着只要 `verdict='pass'`，即使 `status='blocked'` 也会通过。操作员手动 "修复" stuck file 时容易误用。
- **Suggested Fix**: 当两字段都存在时要求一致性：`if not (verdict_ok and status_ok): ...`。或提取 `_evidence_passes(evidence)` 统一判定。

---

### P2-3: malformed JSON evidence crash sync_worker

- **File**: `skills/flutter-app-generator/gapp_queue.py` L123-126, L1059
- **Category**: reliability
- **Description**: `read_json` 未捕获 JSONDecodeError。Worker 被 kill 后半写文件会导致 sync 反复崩溃且无法恢复。
- **Suggested Fix**: `write_json` 使用原子写（write-temp + `os.replace`）；`read_json` 包裹 try/except，返回结构化 blocker。

---

### P2-4: 冗余 `getattr(args, ...)` 掩盖 typo

- **File**: `skills/flutter-app-generator/gapp.py` L2652-2659
- **Category**: maintainability
- **Description**: 所有 6 个字段都由 goal subparser 定义了默认值，`getattr` 引入第二默认源且吞掉 AttributeError。
- **Suggested Fix**: 改为直接 `args.platform`、`args.emulator` 等。

---

### P2-5: evidence 写入块重复 5 次，PR 新增第 6 次

- **File**: `skills/flutter-app-generator/gapp_gcw_worker.py` L113-177
- **Category**: maintainability / DRY
- **Description**: 五个 `write_json(ref, {...})` 块共享相同 shape，boolean 双写 `status/verdict` 容易漂移。
- **Suggested Fix**: 提取 `_write_evidence_file(ref, *, schema_version, ok, blocker, **fields)` 消除重复。

---

### P2-6: `source_repo_readback` gate 检查方式与其余三个不一致

- **File**: `skills/flutter-app-generator/gapp_queue.py` L1064
- **Category**: consistency
- **Description**: `source_repo_readback` 只查 `status`，其余三个查 `verdict or status`。
- **Suggested Fix**: 统一使用 `_evidence_passes(evidence)` helper。

---

### P2-7: 6 个新 CLI 参数无端到端透传测试

- **File**: `skills/flutter-app-generator/gapp.py` L4322-4328; `tests/test_issue104_gapp_production_lane.py`
- **Category**: test-coverage
- **Description**: `--platform / --ios-simulator-target / --emulator / --package-acceptance / --allow-blocked-acceptance / --advisory-package-readiness-gates` 无任何用例传入并断言落盘 command。
- **Suggested Fix**: 新增 2 个端到端用例验证 CLI 参数正确透传到 `package_builder_lane.json` 的 `command` 字段。

---

### P2-8: Test assertions only check `is_file()` — false confidence

- **File**: `tests/test_issue104_gapp_production_lane.py` L61-62, L133-134
- **Category**: test-quality
- **Description**: 新增断言仅验证文件存在，不检查 schema_version / mode / entrypoint / claim_boundary。
- **Suggested Fix**: 读 JSON 后 assert 核心契约字段。

---

## P3 — Nice to Have

| # | 标题 | 文件 | 说明 |
|---|------|------|------|
| P3-1 | `required_after/required_before` 纯装饰 | gapp_queue.py L402-404 | 无代码执行，要么实现要么移除 |
| P3-2 | `--emulator` 在 acceptance=False 时静默丢弃 | gapp_queue.py L390-393 | 始终转发或记录抑制 |
| P3-3 | `--emulator hermes_api36` 在 platform=ios 时仍注入 | gapp_queue.py L393 | Gate on `platform in ('android','both')` |
| P3-4 | `package_builder_lane_ref` 始终指向 planned 合约 | gapp_queue.py / gapp.py | 考虑暴露 contract + readback 两个 ref |
| P3-5 | `options: dict[str, Any]` 掩盖契约 | gapp_queue.py L361 | 考虑 TypedDict |
| P3-6 | 重复 `read_json(Path(str(...)))` 模式 | gapp_queue.py L1059-1063 | 提取 `_read_ref()` helper |

---

## Residual Risks

1. **部署窗口竞争**：升级期间仍在运行的旧版 worker 写出的 readback 将被新版 sync 拒绝。
2. **gate 信号退化**：`package_builder_lane` 在 bundled worker 下永远不会独立于 `black_box_evidence` 触发。
3. **外部 worker 兼容**：任何第三方 GCW/Codex worker 如未同步升级，将永久 blocked。
4. **混版 queue**：旧二进制创建的 job.json 在新版读取时可能缺少 `package_builder_lane` artifact_refs。

---

## Recommended Merge Checklist

- [ ] P1-1: 增加旧 readback 迁移垫片
- [ ] P1-2: intent 前插入 `'--'` 分隔符
- [ ] P1-3: 新增 `build_package_builder_lane_contract` 参数化单测
- [ ] P1-4: 新增 package_builder_lane gate sad-path 测试
- [ ] P2-1~P2-8: 评估并修复（建议至少修 P2-2 和 P2-3）
- [ ] 运行完整测试套件确认无回归
