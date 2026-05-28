---
title: iOS simulator feature acceptance must separate report semantics from live runtime proof
date: 2026-05-14
category: integration-issues
module: automated-flutter-app-generator
problem_type: integration_issue
component: tooling
symptoms:
  - Story #187 required iOS simulator install, launch, screenshots, probes, and per-function evidence.
  - Initial GCW runtime could not discover a simulator because CoreSimulatorService failed.
  - Focused tests verified ios_feature_acceptance_report.json semantics before later manual closeout proved live runtime coverage.
root_cause: transient_runtime_setup
resolution_type: tooling_addition_and_runtime_recheck
severity: high
tags: [gcw, ios, simulator, blackbox, acceptance, flutter, simctl]
---

# iOS simulator feature acceptance must separate report semantics from live runtime proof

## Problem
Story #187 needed the unsigned iOS simulator lane to follow the same per-function acceptance contract as Android. The implementation adds `ios_feature_acceptance_report.json` generation and evidence-gated coverage semantics, while preserving truthful blocked semantics when live runtime prerequisites are unavailable.

## Symptoms
- `xcrun simctl list devices available --json` failed with CoreSimulatorService connection invalid/refused and could not initialize the simulator device set.
- No simulator UDID was available, so install, launch, screenshot capture, probe capture, and per-function journeys could not run.
- Focused tests passed for report shape and blocked semantics, but black-box acceptance had to remain `skipped_blocked`.
- Broader `tests/test_smoke_gapp.sh` was also environment-blocked because Flutter attempted to write `/Users/wangrenzhu/work/flutter-sdk/flutter/bin/cache/engine.stamp` outside the writable sandbox.

## What Didn't Work
- Treating focused unit tests as runtime acceptance would have overstated delivery. They prove blocked-report behavior and evidence-gating logic, not simulator execution.
- Retrying black-box acceptance without a healthy `simctl` service could not progress past simulator discovery.
- Running the broader smoke suite inside the same sandbox did not provide a substitute signal because the Flutter SDK cache write was outside the allowed writable roots.

## Solution
Add the iOS feature acceptance report as a first-class artifact, but keep the runtime verdict truthful:

- generate `ios_feature_acceptance_report.json` when an iOS acceptance plan is present;
- include per-function rows, blocker propagation, reconciliation fields, and covered/missing function IDs;
- only set `exercised=true` when function-specific evidence exists, not from generic app startup actions;
- attach the report to the manifest and product report;
- when simulator startup fails, emit a blocked report and keep black-box acceptance as `skipped_blocked`.

The focused verification commands used by the GCW phases were:

```bash
PYTHONPYCACHEPREFIX=/tmp/gcw-pycache-codex-blackbox-r3 python3 tests/test_ios_feature_acceptance_report.py
PYTHONPYCACHEPREFIX=/tmp/gcw-pycache-codex-blackbox-r3 python3 tests/test_gapp_acceptance_status.py
PYTHONPYCACHEPREFIX=/tmp/gcw-pycache-codex-blackbox-r3 python3 -m py_compile skills/flutter-app-generator/gapp.py tests/test_ios_feature_acceptance_report.py tests/test_gapp_acceptance_status.py
```

Manual closeout re-ran the full unsigned simulator lane after `simctl` recovered:

```bash
python3 skills/flutter-app-generator/gapp.py generate "..." \
  --platform ios \
  --ios-simulator-target <booted-simulator-udid> \
  --acceptance \
  --allow-blocked-acceptance \
  --output-dir <evidence-dir> \
  --force \
  --json
```

The recovered run produced `gapp_manifest.json status=pass`, `ios_acceptance_report.json verdict=pass`, and `ios_feature_acceptance_report.json verdict=pass` with 4/4 planned functions covered and no untested committed functions.

## Why This Works
The Story #187 acceptance criteria contain two different proof levels: implementation/report semantics and live simulator execution. Keeping those verdicts separate lets the code path improve without converting an unavailable simulator into a false pass.

The report can truthfully describe platform-specific blockers when needed, while the black-box gate still requires a later run that proves install, launch, screenshots/probes, and per-function coverage on a real simulator.

## Prevention
- Preserve separate statuses for `implemented_verified`, `implemented_synthetic_verified_runtime_blocked`, and `blocked_runtime_not_executed`.
- Before claiming black-box acceptance, require a successful `simctl` discovery plus live install, launch, screenshot/probe capture, and per-function evidence.
- Keep `exercised=true` evidence-gated by function identity so generic launch actions cannot satisfy feature coverage.
- If Flutter SDK cache writes are sandbox-blocked, record the smoke as environment-blocked instead of using it as a runtime substitute.

## Related Issues
- https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/187
- https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/183
- target-repo/docs/solutions/integration-issues/gcw-appspec-to-apk-blackbox-acceptance-2026-05-12.md
