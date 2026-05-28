---
title: GCW AppSpec to APK black-box acceptance needs runtime evidence and review-asset truthfulness
date: 2026-05-12
category: integration-issues
module: automated-flutter-app-generator
problem_type: integration_issue
component: tooling
symptoms:
  - Generated AppSpec-to-APK pipeline passed build checks but still emitted a default Flutter counter widget test.
  - Review asset screenshot briefs described product-tier screens that did not exist in the timer app.
  - Final story closeout required runtime readback, issue comments, and Kanban or checkbox sync evidence.
root_cause: missing_workflow_step
resolution_type: workflow_improvement
severity: high
tags: [gcw, appspec, flutter, apk, blackbox, review-assets, acceptance]
---

# GCW AppSpec to APK black-box acceptance needs runtime evidence and review-asset truthfulness

## Problem
Story #137 required proof that an AppSpec could produce an A-package artifact or automated production pipeline evidence, and that smoke/readback showed semantic consistency with the AppSpec. A successful `gapp generate` and APK build were not enough by themselves, because review found generated artifacts that could misrepresent the app and the final acceptance gate needed runtime evidence.

## Symptoms
- `outputs/focus-timer-mvp/apk/app-debug.apk` was produced successfully, but the generated `test/widget_test.dart` still contained default counter-app assumptions before the debug fix.
- Review asset screenshot briefs described bottom navigation, lists, KPI cards, and settings screens even though the actual `timer_tracker` app is a single-screen Pomodoro timer.
- The compliance manifest originally treated review-asset claims as passing without computing them from the selected template.
- Direct `flutter test` and `flutter analyze` reruns later became sandbox-blocked because Flutter tried to write `/Users/wangrenzhu/development/flutter/bin/cache/engine.stamp` outside writable roots.
- Issue/Kanban closeout could not be marked fully complete because no Hermes Kanban API/tool was available, issue #137 body checkboxes remained unchecked, and bug issues #143/#144 stayed open pending publish or explicit closeout.

## What Didn't Work
- Treating `flutter analyze` plus APK build as complete acceptance missed the broken default widget test.
- Reusing product-tier screenshot briefs for every template produced review-deceptive assets for specialized templates like `timer_tracker`.
- Claiming final issue acceptance from runtime success alone would have overstated delivery, because closeout/writeback gates remained only partially satisfied.

## Solution
Use a staged acceptance chain and keep each claim tied to a concrete artifact.

1. Run the pipeline and preserve manifest/build evidence:
   - `outputs/focus-timer-mvp/gapp_manifest.json` with `"status": "pass"`.
   - `outputs/focus-timer-mvp/apk/build_metadata.json` with `"status": "success"` and `build_exit_code: 0`.
   - APK `outputs/focus-timer-mvp/apk/app-debug.apk`, size `144590186` bytes, SHA256 `0267c31526f57bd106e006cf2afbb16a2e7c382f57609f1021f70641421a5f22`.

2. Fix generated tests so the output app is not a stale Flutter counter artifact:

```dart
testWidgets('generated app renders home screen', (WidgetTester tester) async {
  await tester.pumpWidget(const MyApp());
  await tester.pump();

  expect(find.byType(MaterialApp), findsOneWidget);
  expect(find.text('专注番茄钟'), findsWidgets);
  expect(find.text('25:00'), findsOneWidget);
  expect(find.text('Start'), findsOneWidget);
  expect(find.text('Reset'), findsOneWidget);
  expect(find.byIcon(Icons.add), findsNothing);
});
```

3. Dispatch review-asset generation by template, with `timer_tracker` scenes limited to real states:
   - ready state with `25:00`, `Start`, and `Reset`;
   - running state with `Pause`;
   - completion dialog with `Complete!`.

4. Compute or carry a template-specific compliance profile instead of hardcoding generic truth claims:

```json
{
  "features_match_implementation": true,
  "no_platform_misinformation": true,
  "no_review_deception": true,
  "traceable_to_appspec": true,
  "asset_profile": "timer ready/running/complete states"
}
```

5. Run black-box acceptance against the APK and generated project. The final accepted runtime evidence was produced by:

```bash
python3 skills/flutter-blackbox-acceptance/acceptance.py \
  --project-dir outputs/focus-timer-mvp/generated/app \
  --apk outputs/focus-timer-mvp/apk/app-debug.apk \
  --review-assets outputs/focus-timer-mvp/review_assets \
  --appspec outputs/focus-timer-mvp/appspec.yaml \
  --output-dir /tmp/gcw-codex-blackbox-acceptance-r2-20260512T024147Z
```

The fresh run passed with `install_ok=true`, `launch_ok=true`, `app_in_foreground=true`, device `emulator-5554`, package `com.example.app`, screenshot `first_screen.png`, and all semantic consistency checks passing.

## Why This Works
The issue acceptance criteria mix artifact production, runtime semantic readback, and workflow closeout. Splitting those into separate verdicts prevents an APK build from masking generated-artifact defects, and prevents a runtime pass from falsely completing Kanban/issue writeback.

The key rule is:

- pipeline artifact: verified by manifest, build metadata, APK path, size, and SHA;
- semantic consistency: verified by source markers and emulator black-box acceptance;
- closeout/writeback: verified separately by issue comments, checkbox state, bug issue state, and Kanban write availability.

## Prevention
- Always include a generated-app widget test that asserts app-specific UI markers and asserts the default counter icon is absent.
- Keep review-asset briefs template-specific. For specialized templates, do not mention product-tier navigation, KPI cards, settings tabs, or features absent from `lib/main.dart`.
- Treat compliance manifests as evidence summaries, not marketing copy. Compute fields from the template profile or leave them out until verified.
- Record `PASS`, `PARTIAL_PASS`, and `BLOCKED_SKIPPED` separately for runtime, semantic, and closeout gates.
- When Flutter SDK cache writes are sandbox-blocked, do not claim direct `flutter test` or `flutter analyze` reruns. Use previously captured evidence only if the artifact clearly records it, and mark reruns as blocked/skipped.

## Related Issues
- https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/137
- https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/143
- https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/144

