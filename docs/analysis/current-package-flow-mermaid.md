# Current Package Flow Mermaid

```mermaid
flowchart TD
  %% Evidence: README.md:7, 20-27; bin/gapp:1-10; skills/flutter-app-generator/gapp.py:2196-2759
  %% Confidence: High for current /gapp generate executable flow. Medium for downstream PackagePipeline #292 because it is planning/archive docs, not current runtime.

  A[用户输入自然语言需求] --> B[bin/gapp generate]
  B --> C[初始化输出目录 outputs/slug]
  C --> D[写入 gapp_manifest.json status=running]
  D --> E[P0 市场/创意阶段<br/>market_intelligence + creative_strategy]

  E --> F[P1 编译 AppSpec<br/>flutter-appspec-compiler/compile.py]
  F --> G[P1 校验 AppSpec<br/>validate.py + topic_strategy_gate]
  G -->|blocked| Z1[写 blocker/product report/readiness report<br/>manifest status=blocked]
  G -->|pass| H[P2 生成 Flutter 项目<br/>flutter-template-runtime/generate.py]
  H --> I{flutter_analyze_passed?}
  I -->|否| Z2[PipelineError<br/>manifest fail/blocked + 早期产物引用]
  I -->|是| J[P3 生成提审素材<br/>flutter-review-assets/generate_assets.py]

  J --> K[派生 QA Gate<br/>qa_report.md]
  J --> L[派生 Compliance Gate<br/>compliance_report.md]
  K --> M{QA/Compliance 都 passed?}
  L --> M
  M -->|否| Z3[阻断<br/>review assets 未能证明真实项目/合规一致]
  M -->|是| N[P3b 功能契约<br/>feature_inventory.json<br/>feature_acceptance_plan.json]

  N --> O{存在 blocked features?}
  O -->|是| Z4[阻断<br/>metadata-only / runtime-missing claim]
  O -->|否| P{platform}

  P -->|android / both| Q[P4 Android 构建<br/>flutter-apk-builder/build_apk.py]
  Q --> R[产物<br/>apk/app-release.apk<br/>build_metadata.json<br/>build.log]
  R --> S[生成 slim final delivery zip<br/>final_delivery/*-android-arm64-release-delivery.zip]

  P -->|ios / both| T[P4 iOS simulator build<br/>unsigned_simulator lane]
  T --> U[ios/build_metadata.json<br/>ios .app bundle]
  U --> V[P5 iOS simulator acceptance<br/>ios_acceptance_report<br/>ios_feature_acceptance_report]

  S --> W{--acceptance 且 Android APK 存在?}
  W -->|是| X[P5 Android 黑盒验收<br/>install + launch + screenshot/log/window]
  W -->|否| Y[acceptance_status=not_run]
  X --> X1{verdict pass?}
  X1 -->|否且未 allow_blocked| Z5[阻断/失败<br/>写 acceptance reroute]
  X1 -->|pass 或 allow_blocked| AA[汇总 acceptance 状态]

  V --> AA
  Y --> AA
  AA --> AB[写 Story 158 acceptance_report.md]
  AB --> AC[计算 final_manifest_status<br/>pass / blocked / fail]
  AC --> AD[汇总 artifacts + production_bundle + artifact_refs]

  AD --> AE[写 Story223 package gates<br/>默认 advisory<br/>可显式 enforce blocking]
  AE --> AF[写 rework_records.json]
  AF --> AG[写 product_readiness_report.md/json]
  AG --> AH[写 product_report.md/json]
  AH --> AI{--stage-source-repo 或 --publish-source-repo?}

  AI -->|否| AJ[最终写 manifest<br/>GAPP PASS 或 blocked/fail]
  AI -->|是| AK[P6 源码仓库交付<br/>source_repo staging/private GitHub]
  AK --> AL{source repo audit/readback pass?}
  AL -->|否| Z6[阻断<br/>P6 source repo audit/publish failed]
  AL -->|是| AJ

  AJ --> AM[最终交付包事实源<br/>gapp_manifest.json]
  AM --> AN[默认核心交付<br/>APK + slim zip + AppSpec + 源码 + 素材 + 报告]

  AN -.外部/CI 可追加.-> AO[metadata consistency gate<br/>flutter-metadata-consistency/check.py]
  AO -.要求.-> AP[acceptance PASS + runtime readback<br/>否则 overall_verdict=BLOCK]

  AN -.规划归档，不是当前运行主线.-> AQ[#298/#292 PackagePipeline gates]
  AQ --> AR[Flutter/iOS scaffold<br/>Podfile/workspace<br/>iOS mutation/version/orientation]
  AQ --> AS[Assets/StoreKit/Xcode/signing/git/evidence pack]
  AS --> AT[签名/ASC/MFA/payment = manual_sensitive_blocker]
```
