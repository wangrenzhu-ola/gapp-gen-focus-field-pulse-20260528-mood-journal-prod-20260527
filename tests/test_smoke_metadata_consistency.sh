#!/usr/bin/env bash
# Smoke tests for flutter-metadata-consistency.
set -euo pipefail
cd "$(dirname "$0")/.."

OUTDIR="/tmp/flutter-metadata-consistency-smoke-$$"
trap 'rm -rf "$OUTDIR"' EXIT
mkdir -p "$OUTDIR"

echo "=== Smoke Test: flutter-metadata-consistency ==="

cat > "$OUTDIR/appspec.yaml" <<'YAML'
version: 1
name: focus_timer
app:
  display_name: Focus Timer
  category: productivity
  template: timer_tracker
  platforms: [android]
  bundle_id_hint: com.example.focustimer
user_value: Help users stay focused with a Pomodoro timer.
pages:
  - id: home
    title: Focus Timer
    purpose: Start, pause, and complete a focus timer session.
flows:
  - id: run_timer
    steps:
      - Start timer
      - Pause timer
      - Complete focus session
data_model:
  persistence: none
permissions: []
assets:
  icon: required
  launch_image: required
  screenshots_min: 3
store_metadata:
  short_description: Stay focused with a Pomodoro timer.
  privacy_notes: No data collection.
acceptance:
  - App launches to the timer screen.
YAML

python3 skills/flutter-review-assets/generate.py \
  "$OUTDIR/appspec.yaml" \
  --project-dir . \
  --output-dir "$OUTDIR/review-assets" \
  --platform android \
  --json > "$OUTDIR/review_summary.json"

mkdir -p "$OUTDIR/acceptance"
printf 'png evidence\n' > "$OUTDIR/acceptance/screenshot.png"
cat > "$OUTDIR/acceptance/acceptance_result.json" <<JSON
{
  "verdict": "PASS",
  "screenshot_path": "$OUTDIR/acceptance/screenshot.png",
  "steps": [
    {"step": "launch", "status": "pass"},
    {"step": "screenshot", "status": "pass", "path": "$OUTDIR/acceptance/screenshot.png"}
  ]
}
JSON
sleep 1
touch "$OUTDIR/acceptance/acceptance_result.json" "$OUTDIR/acceptance/screenshot.png"

python3 skills/flutter-metadata-consistency/check.py \
  --appspec "$OUTDIR/appspec.yaml" \
  --review-assets-dir "$OUTDIR/review-assets" \
  --acceptance-dir "$OUTDIR/acceptance" \
  --output-dir "$OUTDIR/metadata-pass" \
  --json > "$OUTDIR/pass_report.json"

python3 -c "
import json
r = json.load(open('$OUTDIR/metadata-pass/metadata_consistency_report.json'))
assert r['overall_verdict'] == 'PASS', r
assert any(f['id'] == 'runtime_readback_linked' for f in r['findings'])
assert all(f['source_artifacts'] or f['output_artifacts'] for f in r['findings'])
print('PASS: happy path report emitted')
"

python3 -c "
import json
p = '$OUTDIR/review-assets/screenshot_plan.json'
shots = json.load(open(p))
shots[0]['description'] = 'AI crypto trading dashboard with brokerage execution and wallet balances'
shots[0]['captures_feature'] = 'Real time stock market predictions and automated crypto brokerage trades'
json.dump(shots, open(p, 'w'), indent=2)
"
set +e
python3 skills/flutter-metadata-consistency/check.py \
  --appspec "$OUTDIR/appspec.yaml" \
  --review-assets-dir "$OUTDIR/review-assets" \
  --acceptance-dir "$OUTDIR/acceptance" \
  --output-dir "$OUTDIR/metadata-screenshot-overclaim" > /dev/null
overclaim_status=$?
set -e
test "$overclaim_status" -ne 0
python3 -c "
import json
r = json.load(open('$OUTDIR/metadata-screenshot-overclaim/metadata_consistency_report.json'))
assert r['overall_verdict'] == 'BLOCK', r
assert any(f['id'] == 'screenshot_plan_claims_unsupported_features' for f in r['findings']), r
print('PASS: screenshot overclaims block even when screen id is valid')
"
python3 skills/flutter-review-assets/generate.py \
  "$OUTDIR/appspec.yaml" \
  --project-dir . \
  --output-dir "$OUTDIR/review-assets" \
  --platform android \
  --json > "$OUTDIR/review_summary.json"
sleep 1
touch "$OUTDIR/acceptance/acceptance_result.json" "$OUTDIR/acceptance/screenshot.png"

mkdir -p "$OUTDIR/no-acceptance"
set +e
python3 skills/flutter-metadata-consistency/check.py \
  --appspec "$OUTDIR/appspec.yaml" \
  --review-assets-dir "$OUTDIR/review-assets" \
  --acceptance-dir "$OUTDIR/no-acceptance" \
  --output-dir "$OUTDIR/metadata-missing" \
  --json > "$OUTDIR/missing_report.json"
missing_status=$?
set -e
test "$missing_status" -ne 0
python3 -c "
import json
r = json.load(open('$OUTDIR/metadata-missing/metadata_consistency_report.json'))
assert r['overall_verdict'] == 'BLOCK', r
assert any(f['id'] == 'missing_acceptance_result' for f in r['findings'])
print('PASS: missing acceptance blocks')
"

mkdir -p "$OUTDIR/blocked-acceptance"
cat > "$OUTDIR/blocked-acceptance/acceptance_result.json" <<'JSON'
{"verdict": "BLOCK", "blocker": "App not visible"}
JSON
set +e
python3 skills/flutter-metadata-consistency/check.py \
  --appspec "$OUTDIR/appspec.yaml" \
  --review-assets-dir "$OUTDIR/review-assets" \
  --acceptance-dir "$OUTDIR/blocked-acceptance" \
  --output-dir "$OUTDIR/metadata-blocked" > /dev/null
blocked_status=$?
set -e
test "$blocked_status" -ne 0
python3 -c "
import json
r = json.load(open('$OUTDIR/metadata-blocked/metadata_consistency_report.json'))
assert r['overall_verdict'] == 'BLOCK', r
assert any(f['id'] == 'acceptance_not_passed' for f in r['findings'])
print('PASS: BLOCK acceptance remains BLOCK')
"

mkdir -p "$OUTDIR/pass-no-readback"
cat > "$OUTDIR/pass-no-readback/acceptance_result.json" <<'JSON'
{"verdict": "PASS", "steps": [{"step": "launch", "status": "pass"}]}
JSON
sleep 1
touch "$OUTDIR/pass-no-readback/acceptance_result.json"
set +e
python3 skills/flutter-metadata-consistency/check.py \
  --appspec "$OUTDIR/appspec.yaml" \
  --review-assets-dir "$OUTDIR/review-assets" \
  --acceptance-dir "$OUTDIR/pass-no-readback" \
  --output-dir "$OUTDIR/metadata-no-readback" > /dev/null
readback_status=$?
set -e
test "$readback_status" -ne 0
python3 -c "
import json
r = json.load(open('$OUTDIR/metadata-no-readback/metadata_consistency_report.json'))
assert r['overall_verdict'] == 'BLOCK', r
assert any(f['id'] == 'missing_runtime_readback' for f in r['findings'])
print('PASS: PASS acceptance without readback blocks')
"

echo "=== All flutter-metadata-consistency smoke tests passed ==="
