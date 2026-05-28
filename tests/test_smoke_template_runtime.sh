#!/usr/bin/env bash
# Smoke test for flutter-template-runtime (P2)
set -euo pipefail
cd "$(dirname "$0")/.."

FLUTTER_BIN="${FLUTTER_BIN:-flutter}"
OUTDIR="/tmp/flutter-template-runtime-smoke-$$"
trap 'rm -rf "$OUTDIR"' EXIT

echo "=== Smoke Test: flutter-template-runtime ==="
mkdir -p "$OUTDIR"

# Test 1: timer_tracker template from compiled YAML
echo "--- Test 1: timer_tracker from YAML ---"
python3 skills/flutter-template-runtime/generate.py \
  examples/appspec.focus-timer-compiled.yaml \
  --output-dir "$OUTDIR/t1" \
  --flutter "$FLUTTER_BIN" \
  --json > "$OUTDIR/t1_summary.json"

python3 -c "
import json, sys
s = json.load(open('$OUTDIR/t1_summary.json'))
assert s['flutter_analyze_passed'], f'Analyze failed: {s[\"blocker\"]}'
assert s['template'] == 'timer_tracker'
print('PASS: timer_tracker template generates and analyzes clean')
"

# Test 2: single_tool_utility template from compiled JSON
echo "--- Test 2: single_tool_utility from JSON ---"
python3 skills/flutter-template-runtime/generate.py \
  examples/appspec.expense-tracker-compiled.json \
  --output-dir "$OUTDIR/t2" \
  --flutter "$FLUTTER_BIN" \
  --json > "$OUTDIR/t2_summary.json"

python3 -c "
import json, sys
s = json.load(open('$OUTDIR/t2_summary.json'))
assert s['flutter_analyze_passed'], f'Analyze failed: {s[\"blocker\"]}'
assert s['template'] == 'single_tool_utility'
print('PASS: single_tool_utility template generates and analyzes clean')
"

# Test 3: Generated project has lib/main.dart
echo "--- Test 3: project structure ---"
test -f "$OUTDIR/t1/"*/lib/main.dart || { echo "FAIL: main.dart not found"; exit 1; }
test -f "$OUTDIR/t1/"*/generation_summary.json || { echo "FAIL: summary not found"; exit 1; }
echo "PASS: project structure correct"

echo "=== All flutter-template-runtime smoke tests passed ==="
