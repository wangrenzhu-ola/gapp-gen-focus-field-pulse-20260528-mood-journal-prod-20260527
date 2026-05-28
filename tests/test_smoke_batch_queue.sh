#!/usr/bin/env bash
# Smoke test for Story #173 batch queue, cache, metrics, and per-job evidence contract.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
OUTDIR="${BATCH_QUEUE_OUTDIR:-/tmp/story-173-batch-queue-$$}"
trap 'rm -rf "$OUTDIR"' EXIT

cd "$REPO_DIR"

echo "=== Smoke Test: Story #173 batch queue dry-run classification ==="

python3 skills/flutter-production-metrics/batch_runner.py \
  --output-dir "$OUTDIR" \
  --jobs 3 \
  --json > "$OUTDIR.stdout.json"

python3 - <<PY
import json
from pathlib import Path
outdir = Path('$OUTDIR')
summary = json.load(open(outdir / 'batch-summary.json'))
assert summary['schema_version'] == 'gapp-batch-summary.v1', summary
assert summary['story_id'] == 'ai-infra-demand-pool#173', summary
assert summary['queue']['requested_count'] == 10, summary['queue']
assert summary['queue']['jobs'] == 3, summary['queue']
assert summary['metrics']['total_jobs'] == 10, summary['metrics']
assert summary['metrics']['success_rate'] == 0.0, summary['metrics']
assert summary['metrics']['failure_reason_distribution']['dry_run_not_executed'] == 10, summary['metrics']
assert summary['metrics']['average_duration_seconds'] >= 0, summary['metrics']
assert summary['metrics']['rework_count'] == 0, summary['metrics']
assert summary['cache']['cache_hits'] == 0, summary['cache']
for job in summary['jobs']:
    record = Path(job['job_record_path'])
    assert record.exists(), job
    data = json.load(open(record))
    assert data['status'] == 'classified_failure', data
    assert data['failure_classification']['reason_code'] == 'dry_run_not_executed', data
    chain = data['evidence_chain']
    assert chain['job_record']['exists'] is True, chain
    assert chain['acceptance_report']['exists'] is True, chain
    assert chain['rework_records']['exists'] is False, chain
    assert chain['manifest']['path'].endswith('gapp_manifest.json'), chain
    assert data['rework']['record_count'] == 0, data['rework']
    assert data['artifact_retention']['per_job_namespace'] is True, data['artifact_retention']
print('PASS: Story #173 batch queue summary and per-job evidence contract are valid')
PY

echo "=== batch queue smoke passed ==="
