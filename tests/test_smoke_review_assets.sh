#!/usr/bin/env bash
# Smoke test for flutter-review-assets (P3)
set -euo pipefail
cd "$(dirname "$0")/.."

OUTDIR="/tmp/flutter-review-assets-smoke-$$"
trap 'rm -rf "$OUTDIR"' EXIT

echo "=== Smoke Test: flutter-review-assets ==="
mkdir -p "$OUTDIR"

# Test 1: Generate asset pack from compiled YAML
echo "--- Test 1: Generate asset pack from YAML ---"
python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.focus-timer-compiled.yaml \
  --output-dir "$OUTDIR/pack1" \
  --json > "$OUTDIR/manifest.json"

# Validate manifest structure
python3 -c "
import json, sys

m = json.load(open('$OUTDIR/manifest.json'))
assert m['version'] == 1, 'Missing version'
assert m['app_name'], 'Missing app_name'
assert m['category'] == 'productivity', f'Wrong category: {m[\"category\"]}'
assert 'android' in m['platforms'], 'Missing android platform'
assert m['assets']['asset_file_manifest'] == 'asset_file_manifest.json'
assert m['compliance']['features_match_implementation'] == False
assert m['compliance']['no_review_deception'] == False
assert m['compliance']['traceable_to_appspec'] == True
asset_manifest = json.load(open('$OUTDIR/pack1/asset_file_manifest.json'))
assert asset_manifest['verdict'] == 'blocked'
assert asset_manifest['counts']['runtime_store_screenshot'] == 0
print('PASS: manifest structure valid and blocks missing real files')
"

# Test 1b: --project-dir consumes generated Flutter project evidence
echo "--- Test 1b: Generated project evidence is consumed ---"
python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.focus-timer-compiled.yaml \
  --project-dir examples/generated/focus_timer_app \
  --output-dir "$OUTDIR/pack-project" \
  --json > "$OUTDIR/manifest-project.json"

python3 -c "
import json

m = json.load(open('$OUTDIR/manifest-project.json'))
evidence = m['compliance']['project_evidence']
assert evidence['status'] == 'ready', evidence
assert '_remainingSeconds' in evidence['signals'], evidence
assert not evidence['blockers'], evidence
assert m['compliance']['project_evidence_ready'] == True
assert m['compliance']['features_match_implementation'] == False
risks = json.load(open('$OUTDIR/pack-project/consistency_risks.json'))
categories = {risk['category']: risk for risk in risks['risks']}
assert categories['generated_project_evidence']['status'] == 'clear', categories['generated_project_evidence']
assert categories['real_asset_file_manifest']['status'] == 'blocked', categories['real_asset_file_manifest']
print('PASS: generated project evidence consumed')
"

# Test 1c: real image manifest accepts 4-6 screenshots + icon + launch PNG
echo "--- Test 1c: Real image asset manifest can pass file evidence ---"
mkdir -p "$OUTDIR/real-screenshots"
for i in 1 2 3 4; do
  cp test_output/blackbox_acceptance_smoke/first_screen.png "$OUTDIR/real-screenshots/screenshot_$i.png"
done
cp examples/generated/focus_timer_app/android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png "$OUTDIR/launch.png"

python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.focus-timer-compiled.yaml \
  --project-dir examples/generated/focus_timer_app \
  --screenshot-dir "$OUTDIR/real-screenshots" \
  --launch-image "$OUTDIR/launch.png" \
  --output-dir "$OUTDIR/pack-real-assets" \
  --json > "$OUTDIR/manifest-real-assets.json"

python3 -c "
import json

m = json.load(open('$OUTDIR/manifest-real-assets.json'))
asset_manifest = json.load(open('$OUTDIR/pack-real-assets/asset_file_manifest.json'))
assert asset_manifest['verdict'] == 'ready', asset_manifest
assert asset_manifest['counts']['runtime_store_screenshot'] == 4
assert asset_manifest['counts']['icon'] >= 1
assert asset_manifest['counts']['launch_image'] == 1
for entry in asset_manifest['assets']:
    for key in ['path', 'sha256', 'size', 'dimensions', 'source', 'role']:
        assert key in entry, (key, entry)
    assert entry['sha256'] and entry['size'] > 0
    assert entry['dimensions']['width'] and entry['dimensions']['height']
assert m['compliance']['real_asset_manifest_ready'] == True
assert m['compliance']['real_screenshots_ready'] == True
assert m['compliance']['no_review_deception'] == True
print('PASS: real image file manifest passes')
"

# Test 1d: corrupt image files cannot pass with null dimensions
echo "--- Test 1d: Corrupt image dimensions block readiness ---"
mkdir -p "$OUTDIR/corrupt-screenshots"
for i in 1 2 3; do
  cp test_output/blackbox_acceptance_smoke/first_screen.png "$OUTDIR/corrupt-screenshots/screenshot_$i.png"
done
printf 'not a png' > "$OUTDIR/corrupt-screenshots/screenshot_4.png"

python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.focus-timer-compiled.yaml \
  --project-dir examples/generated/focus_timer_app \
  --screenshot-dir "$OUTDIR/corrupt-screenshots" \
  --launch-image "$OUTDIR/launch.png" \
  --output-dir "$OUTDIR/pack-corrupt-assets" \
  --json > "$OUTDIR/manifest-corrupt-assets.json"

python3 -c "
import json

m = json.load(open('$OUTDIR/manifest-corrupt-assets.json'))
asset_manifest = json.load(open('$OUTDIR/pack-corrupt-assets/asset_file_manifest.json'))
bad_assets = [
    entry for entry in asset_manifest['assets']
    if not entry['dimensions']['width'] or not entry['dimensions']['height']
]
assert bad_assets, asset_manifest
assert asset_manifest['verdict'] == 'blocked', asset_manifest
assert any('missing readable dimensions' in blocker for blocker in asset_manifest['blockers']), asset_manifest
assert m['compliance']['real_asset_manifest_ready'] == False
assert m['compliance']['no_review_deception'] == False
print('PASS: corrupt image dimensions block readiness')
"

# Test 2: All required files exist
echo "--- Test 2: Required files exist ---"
REQUIRED_FILES=(
  "icon_spec.md"
  "launch_image_spec.md"
  "screenshots/scene_01.md"
  "screenshots/scene_02.md"
  "screenshots/scene_03.md"
  "store_listing.md"
  "permissions_privacy.md"
  "preflight_report.md"
  "metadata_bundle.json"
  "metadata_bundle.md"
  "material_pack_precheck.json"
  "material_pack_precheck.md"
  "consistency_risks.json"
  "consistency_risks.md"
  "asset_file_manifest.json"
  "manifest.json"
)

for f in "${REQUIRED_FILES[@]}"; do
  test -f "$OUTDIR/pack1/$f" || { echo "FAIL: missing $f"; exit 1; }
done
echo "PASS: all required files present"

# Test 3: Content traceability - screenshots reference actual app behavior
echo "--- Test 3: Content traceability ---"
python3 -c "
import sys
from pathlib import Path

pack = Path('$OUTDIR/pack1')

# Screenshot briefs must reference actual UI elements from the app
scene1 = (pack / 'screenshots/scene_01.md').read_text()
assert '25:00' in scene1, 'Scene 1 must reference actual timer default'
assert 'Start' in scene1, 'Scene 1 must reference Start button'
assert 'Reset' in scene1, 'Scene 1 must reference Reset button'

scene2 = (pack / 'screenshots/scene_02.md').read_text()
assert 'Pause' in scene2, 'Scene 2 must reference Pause button (running state)'

scene3 = (pack / 'screenshots/scene_03.md').read_text()
assert '00:00' in scene3, 'Scene 3 must reference completion state'

# Store listing must not claim unsupported features
store = (pack / 'store_listing.md').read_text()
assert 'notification' not in store.lower() or 'not implemented' in store.lower(), \
    'Store listing must not claim notification support'
assert 'No claims of notification' in store or 'notification' not in store.lower(), \
    'Should disclaim unsupported features'

# Privacy must reflect no-permissions app
privacy = (pack / 'permissions_privacy.md').read_text()
assert 'None' in privacy, 'Permissions should be None'
assert 'offline' in privacy.lower(), 'Should mention offline operation'

# Preflight must block without real screenshots and image files
preflight = (pack / 'preflight_report.md').read_text()
assert '## Status: FAIL' in preflight, 'Preflight should fail without real image file evidence'

print('PASS: content traceable to actual app behavior')
"

# Test 4: No platform misinformation
echo "--- Test 4: No platform misinformation ---"
python3 -c "
from pathlib import Path

pack = Path('$OUTDIR/pack1')
store = (pack / 'store_listing.md').read_text()

# App is Android-only; should not reference App Store/iOS specifics
# (General references are OK but no iOS-specific submission guidance)
assert 'App Store Connect' not in store, 'Android app should not reference App Store Connect'
assert 'TestFlight' not in store, 'Android app should not reference TestFlight'
print('PASS: no platform misinformation')
"

# Test 5: JSON input support (compiled JSON)
echo "--- Test 5: JSON input ---"
python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.expense-tracker-compiled.json \
  --output-dir "$OUTDIR/pack2" \
  --json > "$OUTDIR/manifest2.json"

python3 -c "
import json
from pathlib import Path

m = json.load(open('$OUTDIR/manifest2.json'))
assert m['version'] == 1
assert m['assets']['icon_spec'] == 'icon_spec.md'
for key in ['metadata_bundle', 'material_pack_precheck', 'consistency_risks']:
    assert key in m['assets'], f'missing Story #138 asset pointer: {key}'
assert m['compliance']['asset_profile'] == 'single-tool home/interaction/result states', m['compliance']
pack = Path('$OUTDIR/pack2')
metadata = json.load(open(pack / 'metadata_bundle.json'))
assert metadata['schema_version'] == 'metadata-bundle.v1'
fields = {row['field']: row for row in metadata['rows']}
for field in ['app_display_name', 'bundle_id_hint', 'privacy_policy_url', 'user_agreement_url', 'support_url', 'matched_kb_refs']:
    assert field in fields, f'metadata bundle missing {field}'
assert metadata['verdict'] == 'blocked', 'Missing legal/support URLs must block QA/Security readiness'
precheck = json.load(open(pack / 'material_pack_precheck.json'))
items = {item['item']: item for item in precheck['items']}
for item in ['logo_icon', 'screenshots', 'store_copy', 'keywords', 'privacy_policy', 'user_agreement', 'domain_h5_or_support_url_when_applicable', 'sdk_package_metadata', 'manual_review_blockers']:
    assert item in items, f'material pack precheck missing {item}'
risks = json.load(open(pack / 'consistency_risks.json'))
categories = {risk['category']: risk for risk in risks['risks']}
for category in ['unsupported_feature_claim', 'screenshot_unimplemented_behavior', 'permission_privacy_mismatch', 'platform_copy_misinformation', 'legal_url_missing_or_stale', 'enterprise_kb_unverified', 'metadata_field_missing']:
    assert category in categories, f'consistency risks missing {category}'
assert categories['legal_url_missing_or_stale']['status'] == 'blocked'
scene_text = '\n'.join((pack / 'screenshots' / f'scene_0{i}.md').read_text() for i in range(1, 4))
for forbidden in ['Bottom NavigationBar with', 'KPI row', 'stat cards', 'SettingsTab', 'HomeTab', 'ListTab']:
    assert forbidden not in scene_text, f'Basic single_tool_utility must not claim product-tier UI: {forbidden}'
store = (pack / 'store_listing.md').read_text()
for forbidden in ['Simple Pomodoro', '25-minute', 'countdown display']:
    assert forbidden.lower() not in store.lower(), f'Generic store listing must not claim unsupported feature: {forbidden}'
assert 'No claims of bottom navigation, KPI dashboards' in store, 'Generic store listing should explicitly disclaim product-tier UI claims'
print('PASS: JSON input works')
"

# Test 6: nonexistent --project-dir must block metadata-to-app consistency
echo "--- Test 6: Missing project-dir blocks consistency ---"
python3 skills/flutter-review-assets/generate_assets.py \
  examples/appspec.focus-timer-compiled.yaml \
  --project-dir "$OUTDIR/does-not-exist" \
  --output-dir "$OUTDIR/pack-missing-project" \
  --json > "$OUTDIR/manifest-missing-project.json"

python3 -c "
import json
from pathlib import Path

manifest = json.load(open('$OUTDIR/manifest-missing-project.json'))
evidence = manifest['compliance']['project_evidence']
assert evidence['status'] == 'missing', evidence
assert manifest['compliance']['project_evidence_ready'] == False
assert manifest['compliance']['features_match_implementation'] == False
assert manifest['compliance']['no_review_deception'] == False
preflight = Path('$OUTDIR/pack-missing-project/preflight_report.md').read_text()
assert '## Status: FAIL' in preflight, preflight
risks = json.load(open('$OUTDIR/pack-missing-project/consistency_risks.json'))
categories = {risk['category']: risk for risk in risks['risks']}
assert categories['generated_project_evidence']['status'] == 'blocked', categories['generated_project_evidence']
assert risks['verdict'] == 'blocked', risks
print('PASS: missing project-dir blocks consistency')
"

echo "=== All flutter-review-assets smoke tests passed ==="
