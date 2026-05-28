---
name: flutter-review-assets
description: Generate App Store / Google Play review-ready assets consistent with the generated Flutter app.
---

# Flutter Review Assets

## Trigger
Use for phase P3: generated app + AppSpec → review asset pack.

## Inputs
- AppSpec (compiled YAML or JSON).
- Generated Flutter app project directory (optional, for metadata extraction).
- Target platform/device/language.

## Outputs
- `icon_spec.md` — Icon generation prompt/specification.
- `launch_image_spec.md` — Launch/splash image specification.
- `screenshots/scene_01.md` ... `scene_03.md` — At least 3 screenshot scene briefs.
- `store_listing.md` — Short and long store descriptions.
- `permissions_privacy.md` — Permissions and privacy explanation.
- `preflight_report.md` — Preflight compliance report.
- `metadata_bundle.json` / `.md` — field-level QA/Security metadata handoff with evidence and blockers.
- `material_pack_precheck.json` / `.md` — logo/icon, screenshots, copy, keywords, legal URL, support/domain, permissions, SDK/package checklist.
- `consistency_risks.json` / `.md` — metadata-to-app consistency risks with severity, evidence, status, and remediation.
- `manifest.json` — Machine-readable asset manifest.

## Usage

```bash
# Install dependencies
pip install -r skills/flutter-review-assets/requirements.txt

# Generate asset pack from compiled AppSpec
python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.focus-timer-compiled.yaml \
  --output-dir output/review-assets \
  --json

# With project directory for metadata
python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.focus-timer-compiled.yaml \
  --output-dir output/review-assets \
  --project-dir examples/generated/focus_timer_app
```

## Options
| Flag | Description |
|------|-------------|
| `appspec` | Path to compiled AppSpec (YAML or JSON) |
| `--output-dir, -o` | Output directory for the asset pack (required) |
| `--project-dir` | Path to generated Flutter project |
| `--json` | Print manifest JSON to stdout |

## Compliance Rules
- Screenshots must represent actual app UI/functionality.
- Do not claim unsupported features.
- Avoid Android/Google Play references in App Store copy and vice versa.
- Asset style can vary per package; no shared brand anchor required.
- Missing privacy policy, user agreement, support URL, domain/H5 evidence, generated images, or real screenshots must be recorded as missing evidence/manual-review blockers instead of fabricated.

## Gate
Asset pack is blocked if it cannot be traced back to real app behavior.

## Testing

```bash
bash tests/test_smoke_review_assets.sh
```

## Example Output
See `examples/review-assets/focus_timer_app/` for a complete generated asset pack.
