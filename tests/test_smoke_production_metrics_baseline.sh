#!/usr/bin/env bash
# Smoke test for Story #157 production metrics contract + baseline runner.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
OUTDIR="${PRODUCTION_BASELINE_OUTDIR:-/tmp/story-157-production-baseline-$$}"
trap 'rm -rf "$OUTDIR"' EXIT

cd "$REPO_DIR"

echo "=== Smoke Test: production metrics baseline dry-run ==="

python3 skills/flutter-production-metrics/baseline_runner.py \
  "A simple daily focus timer app" \
  --output-dir "$OUTDIR" \
  --json > "$OUTDIR.stdout.json"

python3 - <<PY
import json
from pathlib import Path
outdir = Path('$OUTDIR')
manifest = json.load(open(outdir / 'production_manifest.json'))
assert manifest['schema_version'] == 'production-manifest.v1', manifest
assert manifest['story_id'] == 'ai-infra-demand-pool#157', manifest
assert manifest['dry_run'] is True, manifest
assert set(manifest['platforms']) == {'android', 'ios'}, manifest['platforms']
android = manifest['platforms']['android']
ios = manifest['platforms']['ios']
assert android['platform'] == 'android', android
assert android['artifact_type'] == 'apk', android
assert ios['platform'] == 'ios', ios
for key in ['artifact_type', 'simulator_or_device', 'signing_status', 'xcode_version', 'cocoapods_status', 'build_log', 'screenshot', 'blockers', 'readiness_probe']:
    assert key in ios, f'missing iOS key {key}: {ios}'
metrics = manifest['metrics']
assert 'platform_blockers' in metrics, metrics
assert set(metrics['platform_blockers']) == {'android', 'ios'}, metrics['platform_blockers']
mappings = manifest['historical_baseline']['mappings']
assert any(m.get('platform') == 'android' and m.get('freshness') == 'historical_not_story_157_runtime' for m in mappings), mappings
assert any(m.get('platform') == 'ios' and m.get('evidence_class') == 'gap_row' for m in mappings), mappings
print('PASS: production manifest has Android+iOS lanes and #132 historical mapping')
PY

echo "=== production metrics smoke passed ==="
