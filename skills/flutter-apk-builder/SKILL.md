---
name: flutter-apk-builder
description: Build, package, and distribute generated Flutter Android APK artifacts with logs and anomaly diagnostics.
---

# Flutter APK Builder

## Trigger
Use for phase P4: Flutter project → APK artifact and delivery metadata.

## Inputs
- Flutter project directory.
- Build mode: debug/profile/release (default: release).
- Target platform: default `android-arm64` for slim release APK delivery.
- Optional: custom flutter binary path.
- Optional: output directory for artifacts.

## Outputs
- APK file copied to output directory.
- `build.log` — sanitized build log (no signing secrets).
- `build_metadata.json` — artifact metadata: sha256, size_bytes, size_mb, build_mode, flutter_version, duration, apk_path.
- Size anomaly diagnostic report embedded in metadata.

## Usage

```bash
# Basic build (debug mode, default output to <project>/build_output/)
python3 skills/flutter-apk-builder/build_apk.py examples/generated/focus_timer_app

# Specify build mode and output directory
python3 skills/flutter-apk-builder/build_apk.py examples/generated/focus_timer_app \
    --build-mode release \
    --output-dir ./artifacts

# Custom flutter binary path
python3 skills/flutter-apk-builder/build_apk.py examples/generated/focus_timer_app \
    --flutter /opt/flutter/bin/flutter

# Print JSON metadata to stdout
python3 skills/flutter-apk-builder/build_apk.py examples/generated/focus_timer_app --json
```

## Behavior

1. **Android scaffold check**: If the project lacks `android/build.gradle`, runs `flutter create --platforms=android .` to generate the scaffold.
2. **Dependency resolution**: Runs `flutter pub get`.
3. **APK build**: Runs `flutter build apk --<mode>`.
4. **Artifact collection**: Locates APK, copies to output dir, computes sha256.
5. **Size diagnostics**: Evaluates APK size against mode-appropriate thresholds and provides actionable diagnostics if anomalous.
6. **Log sanitization**: Strips lines containing passwords, keystore paths, or signing config.

## Size Anomaly Thresholds

| Build Mode | Warning | Critical |
|---|---|---|
| debug | > 80 MB | > 150 MB |
| profile | > 50 MB | > 100 MB |
| release | > 30 MB | > 80 MB |

When size exceeds thresholds, diagnostics include:
- Build mode explanation (debug is expected 2-5x larger).
- ABI filtering recommendation.
- Asset size check.
- Project path verification.
- R8/ProGuard shrinking (release/profile).

## Rules
- Do not report done when build fails.
- Do not ask user about large APKs before diagnosing build mode, ABI filtering, resource shrinking, and correct project path.
- Never print signing secrets.
- Build logs are sanitized before persisting.

## Gate
APK must exist and be installable or the phase is blocked with exact error evidence.

## Smoke Test

```bash
bash tests/test_smoke_apk_builder.sh
```
