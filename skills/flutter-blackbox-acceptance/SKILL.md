---
name: flutter-blackbox-acceptance
description: Verify generated Flutter APKs through install/startup/basic interaction evidence and route failures back to GCW.
---

# Flutter Black-box Acceptance (P5)

## Purpose

Phase P5 of the automated Flutter app generator pipeline. Performs real black-box
acceptance testing by installing an APK on an Android emulator/device, launching
it, and collecting runtime evidence that the app opens to its first screen.

## Trigger

Use after P4 (APK builder) has produced a debug/release APK and P3 (review assets)
has generated the asset pack.

## Inputs

| Input | Flag | Required | Description |
|-------|------|----------|-------------|
| Project directory | `--project-dir` | Yes | Path to the generated Flutter project |
| APK file | `--apk` | Yes | Path to built APK (from P4 output) |
| Review assets | `--review-assets` | Yes | Path to review asset pack directory (from P3) |
| Output directory | `--output-dir` | Yes | Where to write reports and evidence |
| AppSpec | `--appspec` | No | Compiled AppSpec YAML/JSON for additional checks |
| Emulator AVD | `--emulator` | No | AVD name to boot (e.g., `hermes_api36`) |
| adb path | `--adb` | No | Override adb binary location |
| emulator path | `--emulator-bin` | No | Override emulator binary location |
| Boot timeout | `--boot-timeout` | No | Emulator boot timeout in seconds (default: 120) |
| Dry run | `--dry-run` | No | Validate inputs only, no device interaction |

## Outputs

Written to `--output-dir`:

| File | Format | Description |
|------|--------|-------------|
| `acceptance_report.json` | JSON | Machine-readable full report |
| `acceptance_report.md` | Markdown | Human-readable summary |
| `first_screen.png` | PNG | Screenshot of first screen (when device available) |
| `logcat_filtered.txt` | Text | Filtered logcat lines (Flutter + package) |
| `window_dump.txt` | Text | Focused window state |

## Verdicts

| Verdict | Exit Code | Meaning |
|---------|-----------|---------|
| `pass` | 0 | APK installed, launched, first screen confirmed |
| `fail` | 1 | Install or launch failed with evidence |
| `blocked` | 2 | Prerequisites missing (no device, missing files) |

## Usage

```bash
# Full acceptance with emulator boot
python3 skills/flutter-blackbox-acceptance/acceptance.py \
    --project-dir examples/generated/focus_timer_app \
    --apk build_output/focus_timer_app/app-release.apk \
    --review-assets examples/review-assets/focus_timer_app \
    --appspec examples/appspec.focus-timer-compiled.yaml \
    --output-dir acceptance_output \
    --emulator hermes_api36

# Dry-run (validate inputs and consistency only)
python3 skills/flutter-blackbox-acceptance/acceptance.py \
    --project-dir examples/generated/focus_timer_app \
    --apk build_output/focus_timer_app/app-release.apk \
    --review-assets examples/review-assets/focus_timer_app \
    --output-dir acceptance_output \
    --dry-run
```

## Consistency Checks

The tool verifies metadata alignment between:
- Review asset manifest `app_name` vs. Android manifest `android:label`
- Platform declarations (android in manifest platforms)
- Package ID from project matches installed package
- AppSpec acceptance criteria are defined
- Category is present and non-empty

## Rules

- PR merge, source generation, or APK existence alone is NOT acceptance.
- PASS requires observable runtime evidence (install + launch + foreground).
- BLOCKED is honest — it means the harness is ready but a prerequisite is missing.
- Failure creates structured evidence for debugging.

## Limitations

- Screenshot capture requires a running emulator/device with screencap support.
- No interaction testing beyond first-screen open (future: tap flows).
- Cannot verify visual correctness of screenshots against design specs.
- Emulator boot can be slow (60-120s) and may fail on CI without KVM.

## Gate

Parent Epic can only close after black-box evidence and issue closeout agree.
