---
name: flutter-app-generator
description: 巨风灵光 one-command orchestration for natural-language intent to Flutter MVP production bundle, platform contract, review assets, Android APK, and optional black-box acceptance. `/gapp` remains the legacy/engineering alias.
---

# 巨风灵光 (`/gapp` legacy alias)

## Trigger

Use when the user wants 巨风灵光 to generate a platform-aware Flutter A-package MVP production bundle from a natural-language app idea. Invoke it through `/gapp` or `bin/gapp` while that legacy/engineering alias remains supported.

This is the top-level P0 orchestrator over the existing phase skills:

1. `flutter-appspec-compiler` — natural language intent → AppSpec
2. `flutter-template-runtime` — AppSpec → Flutter project
3. `flutter-review-assets` — AppSpec/project → review asset pack
4. `flutter-apk-builder` — Flutter project → APK + metadata/logs
5. `flutter-blackbox-acceptance` — optional APK install/open evidence

## Quick usage

```bash
# Build Android APK only
bin/gapp generate "帮助用户用番茄钟保持专注" --platform android --slug focus-timer --force

# Build Android while reserving iOS simulator target/blocker contract
bin/gapp generate "帮助用户用番茄钟保持专注" \
  --platform both \
  --ios-simulator-target "iPhone 15" \
  --slug focus-timer-both \
  --force

# Build APK and run Android black-box acceptance
bin/gapp generate "帮助用户用番茄钟保持专注" \
  --platform android \
  --slug focus-timer \
  --acceptance \
  --emulator hermes_api36 \
  --force

# Build package and create/update the private source repo handoff for human clone/optimization
bin/gapp generate "帮助用户用番茄钟保持专注" \
  --platform android \
  --slug focus-timer \
  --publish-source-repo \
  --human-acceptance-owner "吴子荣" \
  --force
```

## App Factory pipeline (issue 139+)

Multi-Story production package/mobile-screenshot work enters the embedded gapp-owned OMX production lane. `/gapp` owns the orchestration envelope: intent classification, brief and feature-inventory refs, OMX run/ledger paths, expected phases, and fail-closed `package_quality_verdict.json`. OMX owns the engineering delivery team evidence: Story decomposition, team worker implementation, Story UltraQA, integration UltraQA, package refs, and runtime mobile screenshots.

Production intents through `gapp generate` (for example `产包`, `手机端截图`, `preview package`, `runtime screenshot`) must not fall back to the legacy local-only Flutter/manual-preview path. Missing OMX/story/team/UltraQA/package/screenshot evidence returns BLOCK. Complete evidence can be supplied for readback/replay with `--omx-evidence-dir`.

Read-only handoff helpers remain available for debugging or explicit operator workflows:

```bash
# Render a stable five-section ralplan brief from an AppSpec
bin/gapp brief examples/appspec.focus-timer.yaml \
  --issue https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/139

# Derive feature_inventory.json (acceptance evidence index for ralplan/ultraqa)
bin/gapp feature-inventory examples/appspec.focus-timer.yaml
```

Standard legacy dispatch surfaces remain disabled for non-production legacy requests. Production package/mobile-screenshot requests are routed into the embedded production lane instead of printing raw manual OMX instructions. See
[`docs/runbooks/issue-139-omx-pipeline.md`](../../docs/runbooks/issue-139-omx-pipeline.md)
for the full operator runbook.

## Outputs

Default output root: `outputs/<slug>/`

```text
outputs/<slug>/
  appspec.yaml
  generated/<flutter_project>/
  review_assets/
  apk/app-release.apk
  apk/build_metadata.json
  apk/build.log
  final_delivery/<slug>-android-arm64-release-delivery.zip
  qa_report.md
  compliance_report.md
  acceptance_report.md
  acceptance/acceptance_report.json      # when --acceptance is used
  acceptance/first_screen.png            # when --acceptance is used
  gapp_manifest.json
```

## Rules

- The default target is an MVP A-package, not an arbitrary complex app builder.
- `gapp_manifest.json` is the machine-readable source of truth for step status, stage provenance, platform contract, and artifact paths.
- `gapp generate` defaults to release `android-arm64` final delivery. Debug/profile APKs are internal evidence and must not be reported as final delivery.
- `production_bundle.android_final_delivery_artifact` records sha256, size, build mode, and target platform; `production_bundle.slim_final_delivery_pack` is an explicit allowlisted ZIP that excludes build/cache/intermediates/duplicate APK entries.
- `--platform` accepts `android`, `ios`, or `both`; `both` means Android build outputs plus iOS contract/blocker fields, while `ios` records the iOS blocker contract without running Android-only generation or APK stages.
- `--ios-simulator-target` records the requested simulator name or UDID for `ios`/`both`; `GAPP_IOS_SIMULATOR_TARGET` is the fallback.
- QA and compliance records must be provenance-backed. Derived checks from `review_assets/manifest.json` use `provenance_type=derived_check`; do not claim Android production success from placeholder-only report files.
- `--acceptance` is required before claiming black-box delivery. APK existence alone is not enough.
- If acceptance is blocked/fails, do not claim PASS unless `gapp_manifest.json` reports `status=pass` and P5 verdict is `pass`.
- Use `--force` only when replacing a disposable output directory.

## Current boundaries

Supported template classes are governed by `flutter-template-runtime`: `timer_tracker`, `single_tool_utility`, `list_detail`, `quiz_game`, `form_submit`, and `media_viewer`.

Full iOS simulator build hardening is outside this skill's current boundary; reserve the CLI and manifest semantics here and report structured iOS blockers until that lane is implemented.

For complex product intents, use Epic/GCW orchestration first to scope the MVP and only pass the scoped app idea into `gapp`.

## Formal test / 正式测试 / A-package delivery requirements (issue #146)

- **Live market readback is mandatory by default.** `gapp generate` now attempts live App Store RSS fetch and live iTunes competitor search by default. Offline seed fallback is only for local development (`--no-live-market-fetch`, `--no-live-competitor-search`, or `GAPP_LIVE_MARKET_FETCH=false`).
- **Offline seed cannot yield formal PASS.** If live fetch/search fails or is skipped, `package_quality_verdict.json` will report `blocked` with `live_market_readback_not_pass` / `competitor_search_not_pass` blockers. Operators must not present this as a formal/A-package delivery.
- **Single lineage is enforced.** The `selected_concept` name must trace through to the final `app_name` in AppSpec/manifest. Mid-run rewrites (e.g. `Focus Field Pulse` → `今日三件事`) block formal PASS with `split_lineage_name_drift`.
- **Manual repair + `gapp generate` is preview/partial only.** Direct generation plus Hermes/manual repair can only be labeled preview/partial unless the production lane proves live market, OMX/worker evidence, source/readback, package, and screenshot evidence in a single lineage.
- When an operator or Hermes asks for "自动做产品创意 / 正式测试", this implies the full live-market-backed production lane. Do not fall back to deterministic offline seed to satisfy the request.
