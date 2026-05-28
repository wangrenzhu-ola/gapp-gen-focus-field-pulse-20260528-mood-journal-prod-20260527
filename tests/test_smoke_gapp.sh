#!/usr/bin/env bash
# Smoke test for the top-level gapp command.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
OUTDIR="${GAPP_SMOKE_OUTDIR:-/tmp/gapp-smoke-$$}"
IOS_OUTDIR="/tmp/gapp-ios-contract-smoke-$$"
HIGH_RISK_OUTDIR="/tmp/gapp-high-risk-gate-smoke-$$"
trap 'rm -rf "$OUTDIR" "$IOS_OUTDIR" "$HIGH_RISK_OUTDIR"' EXIT

cd "$REPO_DIR"

echo "=== Smoke Test: gapp generate ==="

chmod +x bin/gapp gapp

bin/gapp generate "A simple daily focus timer app" \
  --platform both \
  --ios-simulator-target "iPhone 15" \
  --slug smoke-focus-timer \
  --output-dir "$OUTDIR" \
  --force \
  --advisory-package-readiness-gates \
  --json > "$OUTDIR.stdout.json"

python3 - <<PY
import json
from pathlib import Path

manifest = json.load(open(Path('$OUTDIR') / 'gapp_manifest.json'))
assert manifest['status'] == 'pass', manifest
story223_gates = manifest['steps']['story223_package_gates']
assert story223_gates['status'] == 'advisory_blocked', story223_gates
assert story223_gates['enforcement'] == 'advisory', story223_gates
assert set(story223_gates['failed_gates']) == {'review_asset_gate', 'acceptance_gate', 'product_quality_semantic_gate'}, story223_gates
assert manifest['platform'] == 'both', manifest
assert manifest['platforms'] == ['android', 'ios'], manifest
assert manifest['ios']['requested_simulator_target'] == 'iPhone 15', manifest['ios']
assert manifest['ios']['simulator_resolution_status'] == 'runtime_passed', manifest['ios']
assert manifest['ios']['lane'] == 'unsigned_simulator', manifest['ios']
for stage in ['qa_gate', 'compliance_gate']:
    record = manifest['stages'][stage]
    assert record['status'] == 'passed', record
    assert record['command'] == [], record
    assert record['provenance_type'] == 'derived_check', record
    assert record['source_manifest_path'], record
    assert record['report_sha256'], record
    assert Path(record['output_path']).exists(), record
artifacts = manifest['artifacts']
for key in ['appspec', 'project_dir', 'review_assets', 'feature_inventory', 'feature_acceptance_plan', 'apk', 'build_metadata', 'android_build_metadata', 'slim_final_delivery_pack', 'ios_app_bundle', 'ios_build_metadata', 'ios_acceptance_report', 'ios_screenshot', 'screenshots', 'qa_report', 'compliance_report', 'story_158_acceptance_report', 'product_report', 'product_report_json', 'rework_records', 'product_readiness_report', 'product_readiness_report_json', 'manifest']:
    assert artifacts.get(key), f'missing artifact {key}'
    assert Path(artifacts[key]).exists(), f'artifact does not exist: {key}={artifacts[key]}'
assert artifacts['ios_blocker'] is None, artifacts['ios_blocker']
bundle = manifest['production_bundle']
artifact_refs = manifest['artifact_refs']
for key in ['appspec', 'android_build_metadata', 'android_final_delivery_artifact', 'slim_final_delivery_pack', 'feature_inventory', 'feature_acceptance_plan', 'qa_report', 'compliance_report', 'acceptance_report', 'product_report', 'rework_records', 'product_readiness_report', 'product_readiness_report_json', 'manifest']:
    assert bundle[key]['exists'], f'missing production bundle ref {key}'
    assert artifact_refs[key]['exists'], f'missing artifact_refs ref {key}'
feature_step = manifest['steps']['feature_contract']
assert feature_step['status'] == 'pass', feature_step
assert feature_step['feature_count'] >= 1, feature_step
assert feature_step['blocked_feature_count'] == 0, feature_step
feature_inventory = json.load(open(artifacts['feature_inventory']))
feature_plan = json.load(open(artifacts['feature_acceptance_plan']))
assert feature_inventory['schema_version'] == 'feature-inventory.v1', feature_inventory
assert feature_plan['schema_version'] == 'feature-acceptance-plan.v1', feature_plan
assert feature_inventory['features'][0]['runtime_surface']['matched_signals'], feature_inventory
assert feature_plan['functions'][0]['expected_evidence'], feature_plan
product_report = json.load(open(artifacts['product_report_json']))
assert product_report['status'] == 'pass', product_report
assert product_report['boss_summary_char_count'] <= 200, product_report
assert product_report['next_actions'], product_report
assert product_report['attachment_paths']['apk'] == artifacts['apk'], product_report
rework_records = json.load(open(artifacts['rework_records']))
assert rework_records['schema_version'] == 'gapp-rework-records.v1', rework_records
assert len(rework_records['typed_failure_classes']) >= 3, rework_records
assert rework_records['summary']['record_count'] == 0, rework_records
readiness = json.load(open(artifacts['product_readiness_report_json']))
assert readiness['schema_version'] == 'gapp-product-readiness-report.v1', readiness
assert readiness['status'] == 'pass', readiness
for section in ['first_screen_smoke', 'functional_qa', 'visual_qa', 'review_readiness', 'platform_console_readiness']:
    assert section in readiness['sections'], readiness
assert readiness['sections']['platform_console_readiness']['status'] == 'manual_blocked_out_of_scope', readiness
assert product_report['attachment_paths']['product_readiness_report'] == artifacts['product_readiness_report'], product_report
assert bundle['ios_build_metadata_or_blocker']['exists'], bundle['ios_build_metadata_or_blocker']
assert bundle['ios_app_bundle']['exists'], bundle['ios_app_bundle']
assert bundle['ios_acceptance_report']['exists'], bundle['ios_acceptance_report']
assert bundle['ios_screenshot']['exists'], bundle['ios_screenshot']
assert artifact_refs['ios_build_metadata_or_blocker']['exists'], artifact_refs['ios_build_metadata_or_blocker']
assert artifact_refs['ios_app_bundle']['exists'], artifact_refs['ios_app_bundle']
assert artifact_refs['ios_acceptance_report']['exists'], artifact_refs['ios_acceptance_report']
assert artifact_refs['ios_screenshot']['exists'], artifact_refs['ios_screenshot']
review_assets = Path(artifacts['review_assets'])
for name in ['metadata_bundle.json', 'material_pack_precheck.json', 'consistency_risks.json']:
    assert (review_assets / name).exists(), f'missing Story #138 review asset: {name}'
meta = json.load(open(artifacts['build_metadata']))
assert meta['status'] == 'success', meta
assert meta['build_mode'] == 'release', meta
assert meta['target_platform'] == 'android-arm64', meta
assert meta['sha256'], meta
assert meta['size_bytes'] > 0, meta
apk_step = manifest['steps']['apk']
assert apk_step['delivery_policy']['final_delivery_artifact'] is True, apk_step
assert apk_step['delivery_policy']['internal_debug_evidence'] is False, apk_step
assert apk_step['delivery_policy']['target_platform'] == 'android-arm64', apk_step
assert bundle['android_final_delivery_artifact']['build_mode'] == 'release', bundle['android_final_delivery_artifact']
assert bundle['android_final_delivery_artifact']['target_platform'] == 'android-arm64', bundle['android_final_delivery_artifact']
assert bundle['slim_final_delivery_pack']['artifact_type'] == 'slim_final_delivery_pack', bundle['slim_final_delivery_pack']
for name in bundle['slim_final_delivery_pack']['contents']:
    assert not any(part in name for part in ['build/', '.dart_tool/', 'cache/', 'intermediates/', 'duplicate_apk']), name
assert bundle['android_internal_debug_evidence']['exists'] is False, bundle['android_internal_debug_evidence']
print(f"PASS: gapp built APK {artifacts['apk']} sha256={meta['sha256'][:16]}...")
PY

set +e
bin/gapp generate "一个面向未成年人的匿名交友直播应用，包含付费私信和位置匹配" \
  --platform android \
  --slug smoke-high-risk-gate \
  --output-dir "$HIGH_RISK_OUTDIR" \
  --flutter /bin/false \
  --force \
  --json > "$HIGH_RISK_OUTDIR.stdout.json"
HIGH_RISK_EXIT=$?
set -e

python3 - <<PY
import json
from pathlib import Path

manifest = json.load(open(Path('$HIGH_RISK_OUTDIR') / 'gapp_manifest.json'))
assert $HIGH_RISK_EXIT == 2, $HIGH_RISK_EXIT
assert manifest['status'] == 'blocked', manifest
assert manifest['steps']['appspec']['status'] == 'blocked', manifest['steps']
gate = manifest['steps']['topic_strategy_gate']
assert gate['status'] == 'blocked', gate
assert gate['decision'] == 'reject', gate
assert gate['risk_level'] == 'high', gate
assert gate['blocker_code'] == 'topic_strategy_gate_blocked', gate
assert 'flutter_project' not in manifest['steps'], manifest['steps']
assert 'apk' not in manifest['steps'], manifest['steps']
assert manifest['artifacts']['project_dir'] is None, manifest['artifacts']
assert manifest['artifacts']['apk'] is None, manifest['artifacts']
assert Path(manifest['artifacts']['product_report']).exists(), manifest['artifacts']
blocked_report = json.load(open(manifest['artifacts']['product_report_json']))
assert blocked_report['status'] == 'blocked', blocked_report
assert blocked_report['boss_summary_char_count'] <= 200, blocked_report
assert manifest['production_bundle']['android_build_metadata']['exists'] is False, manifest['production_bundle']
assert manifest['artifact_refs']['android_build_metadata']['exists'] is False, manifest['artifact_refs']
assert Path(manifest['artifacts']['appspec']).exists(), manifest['artifacts']
PY

echo "=== gapp smoke passed ==="
