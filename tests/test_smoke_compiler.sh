#!/usr/bin/env bash
# Smoke test for flutter-appspec-compiler (P1)
set -euo pipefail
cd "$(dirname "$0")/.."

echo "=== Smoke Test: compile + validate ==="

# Test 1: Chinese intent → YAML → validate
python3 skills/flutter-appspec-compiler/compile.py "帮助用户用番茄钟保持专注" -o /tmp/smoke_appspec.yaml
python3 skills/flutter-appspec-compiler/validate.py /tmp/smoke_appspec.yaml --json | python3 -c "
import sys, json
r = json.load(sys.stdin)
assert r['valid'], f'Validation failed: {r}'
print('PASS: Chinese intent compiles and validates')
"

# Test 2: English intent → JSON → validate
python3 skills/flutter-appspec-compiler/compile.py "A simple daily expense tracker app" --format json -o /tmp/smoke_appspec.json
python3 skills/flutter-appspec-compiler/validate.py /tmp/smoke_appspec.json --json | python3 -c "
import sys, json
r = json.load(sys.stdin)
assert r['valid'], f'Validation failed: {r}'
print('PASS: English intent compiles and validates')
"

# Test 3: Incomplete spec should fail validation
echo '{"version":1,"name":"x"}' > /tmp/smoke_incomplete.json
EXIT_CODE=0
python3 skills/flutter-appspec-compiler/validate.py /tmp/smoke_incomplete.json || EXIT_CODE=$?
if [ $EXIT_CODE -eq 1 ]; then
  echo "PASS: Incomplete spec correctly blocked (exit 1)"
else
  echo "FAIL: Expected exit 1 for incomplete spec, got $EXIT_CODE"
  exit 1
fi

echo "=== All smoke tests passed ==="
