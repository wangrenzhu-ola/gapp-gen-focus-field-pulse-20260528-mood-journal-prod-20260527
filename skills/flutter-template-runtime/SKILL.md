---
name: flutter-template-runtime
description: Generate a runnable Flutter MVP from AppSpec using governed A-package templates.
---

# Flutter Template Runtime

## Trigger
Use for phase P2: AppSpec → Flutter project source.

## Inputs
- Validated AppSpec (YAML or JSON).
- Template choice, theme, copy, core interaction requirements are derived from AppSpec fields.

## Outputs
- Flutter project directory with complete source (pubspec.yaml, lib/main.dart, tests, analysis_options).
- Generated source summary printed to stdout.
- Analysis/build readiness: passes `flutter analyze` with zero issues.

## Usage

```bash
# Install dependencies
pip install -r skills/flutter-template-runtime/requirements.txt

# Generate a Flutter project from AppSpec
python3 skills/flutter-template-runtime/generate.py <appspec.yaml> --output-dir <output_dir> --flutter <flutter_bin>

# Example
python3 skills/flutter-template-runtime/generate.py examples/appspec.focus-timer-compiled.yaml --output-dir ./output --flutter flutter

# Output JSON summary to stdout
python3 skills/flutter-template-runtime/generate.py examples/appspec.focus-timer-compiled.yaml --output-dir ./output --json
```

## Supported Templates

| Template ID | Description |
|---|---|
| `timer_tracker` | Timer/countdown app with start/pause/reset controls |
| `single_tool_utility` | Single-screen utility app with input/process/output |
| `list_detail` | List with add/remove items |
| `quiz_game` | Multiple-choice quiz with score |
| `form_submit` | Form with validation and submit feedback |
| `media_viewer` | Swipeable media gallery |

All templates in the AppSpec schema are accepted; unsupported ones fall back to `single_tool_utility`.

## Product-tier activation

The richer hero + KPI + multi-page layout (`_build_product_main_dart`) only
activates when **both** of the following hold:

1. The AppSpec's `app.template` is `list_detail` or `single_tool_utility`.
2. The AppSpec includes a `visual` or `domain` block (or both).

Specialized templates (`timer_tracker`, `quiz_game`, `media_viewer`,
`form_submit`) keep their purpose-built layouts even when visual/domain fields
are present. To make the drop visible instead of silent, `generate_project`
emits a `[template-runtime] warning:` line on stderr identifying the template
and the ignored fields, e.g.

```
[template-runtime] warning: template=timer_tracker ignores visual/domain fields; product-tier only activates for list_detail and single_tool_utility
```

The warning never raises and never gates generation — it just makes the
fallback path observable in logs.

## Generated Project Structure

```
<project_name>/
├── pubspec.yaml
├── analysis_options.yaml
├── lib/
│   └── main.dart
├── test/
│   └── widget_test.dart
└── android/
    └── app/src/main/AndroidManifest.xml
```

## MVP Rules
- Generate a real Flutter app, not only static images.
- Start with one complete template class before expanding to arbitrary builders.
- Keep permissions minimal and derived from AppSpec.
- UI and copy must match downstream store assets.
- No secrets or API keys in generated code.

## Gate
Pass `flutter analyze` where Flutter toolchain is available, or write a blocker with exact missing environment/toolchain evidence.

## Smoke Test

```bash
bash tests/test_smoke_template_runtime.sh
```
