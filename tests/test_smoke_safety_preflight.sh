#!/usr/bin/env bash
# Smoke test for safety preflight module.
# Validates all 3 risk levels produce correct outputs.
#
# Exit codes: 0 = all pass, 1 = any assertion fails.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPILER_DIR="$REPO_ROOT/skills/flutter-appspec-compiler"
TMP_DIR=$(mktemp -d)

trap 'rm -rf "$TMP_DIR"' EXIT

PASS=0
FAIL=0

assert_eq() {
    local desc="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then
        echo "  PASS: $desc"
        PASS=$((PASS + 1))
    else
        echo "  FAIL: $desc (expected='$expected', got='$actual')"
        FAIL=$((FAIL + 1))
    fi
}

assert_nonempty() {
    local desc="$1" value="$2"
    if [ -n "$value" ] && [ "$value" != "null" ] && [ "$value" != "[]" ]; then
        echo "  PASS: $desc"
        PASS=$((PASS + 1))
    else
        echo "  FAIL: $desc (value is empty/null)"
        FAIL=$((FAIL + 1))
    fi
}

assert_file_exists() {
    local desc="$1" path="$2"
    if [ -f "$path" ]; then
        echo "  PASS: $desc"
        PASS=$((PASS + 1))
    else
        echo "  FAIL: $desc (file not found: $path)"
        FAIL=$((FAIL + 1))
    fi
}

assert_topic_strategy_contract() {
    local desc="$1" path="$2" expected_decision="$3" expected_risk="$4"
    local result
    result=$(python3 - "$path" "$expected_decision" "$expected_risk" <<'PY'
import json
import sys

path, expected_decision, expected_risk = sys.argv[1:4]
data = json.load(open(path, encoding="utf-8"))
topic_strategy = data.get("topic_strategy")
required = ["decision", "risk_level", "review_risks", "remediation", "metadata_constraints"]

if not isinstance(topic_strategy, dict):
    print("topic_strategy is missing or not an object")
    sys.exit(1)

missing = [field for field in required if field not in topic_strategy]
if missing:
    print("missing required fields: " + ", ".join(missing))
    sys.exit(1)

if topic_strategy["decision"] != expected_decision:
    print(f"decision={topic_strategy['decision']!r}, expected {expected_decision!r}")
    sys.exit(1)

if topic_strategy["risk_level"] != expected_risk:
    print(f"risk_level={topic_strategy['risk_level']!r}, expected {expected_risk!r}")
    sys.exit(1)

if not isinstance(topic_strategy["review_risks"], list):
    print("review_risks must be an array")
    sys.exit(1)

if not isinstance(topic_strategy["remediation"], list) or not topic_strategy["remediation"]:
    print("remediation must be a non-empty array")
    sys.exit(1)

metadata_constraints = topic_strategy["metadata_constraints"]
if not isinstance(metadata_constraints, dict) or not metadata_constraints:
    print("metadata_constraints must be a non-empty object")
    sys.exit(1)

for field in ["source", "fact_source_paths", "source_manifest_path", "source_readback_status", "hktmemory_role", "release_decision", "manual_review_required", "evidence_status"]:
    if field not in metadata_constraints:
        print(f"metadata_constraints.{field} missing")
        sys.exit(1)

if metadata_constraints["hktmemory_role"] != "recall_only":
    print(f"hktmemory_role={metadata_constraints['hktmemory_role']!r}, expected 'recall_only'")
    sys.exit(1)

if metadata_constraints["source_readback_status"] == "usable":
    print("source_readback_status must not claim usable without external source readback")
    sys.exit(1)

if metadata_constraints["evidence_status"] == "usable":
    print("evidence_status must not claim usable without external source readback")
    sys.exit(1)

if expected_risk in {"low", "medium", "high"} and not metadata_constraints["fact_source_paths"]:
    print("metadata_constraints.fact_source_paths must cite at least one enterprise KB source path")
    sys.exit(1)

print("ok")
PY
)
    if [ "$result" = "ok" ]; then
        echo "  PASS: $desc"
        PASS=$((PASS + 1))
    else
        echo "  FAIL: $desc ($result)"
        FAIL=$((FAIL + 1))
    fi
}

echo "=== Safety Preflight Smoke Test ==="
echo ""

# --- Test 1: Low-risk intent ---
echo "[1/6] Low-risk intent: iPad reader"
LOW_OUT="$TMP_DIR/low.json"
LOW_REPORT="$TMP_DIR/low_report.md"

cd "$COMPILER_DIR"
python3 compile.py "一个支持iPad横屏旋转的简单阅读器" \
    --format json --output "$LOW_OUT" --safety-report "$LOW_REPORT" 2>/dev/null

LOW_RISK=$(python3 -c "import json; d=json.load(open('$LOW_OUT')); print(d['safety_review']['risk_level'])")
LOW_TOPIC_RISK=$(python3 -c "import json; d=json.load(open('$LOW_OUT')); print(d['topic_strategy']['risk_level'])")
LOW_MANUAL=$(python3 -c "import json; d=json.load(open('$LOW_OUT')); print(str(d['safety_review']['manual_review_required']).lower())")
LOW_BLOCKERS=$(python3 -c "import json; d=json.load(open('$LOW_OUT')); print(len(d['safety_review']['blockers']))")

assert_eq "risk_level == low" "low" "$LOW_RISK"
assert_eq "topic_strategy risk_level == low" "low" "$LOW_TOPIC_RISK"
assert_topic_strategy_contract "topic_strategy required fields for low risk" "$LOW_OUT" "allow" "low"
assert_eq "manual_review_required == false" "false" "$LOW_MANUAL"
assert_eq "blockers count == 0" "0" "$LOW_BLOCKERS"
assert_file_exists "safety report MD generated" "$LOW_REPORT"

# Validate with validate.py
python3 validate.py "$LOW_OUT" --json > "$TMP_DIR/low_validation.json" 2>/dev/null
LOW_VALID=$(python3 -c "import json; print(json.load(open('$TMP_DIR/low_validation.json'))['valid'])")
assert_eq "passes validation" "True" "$LOW_VALID"

echo ""

# --- Test 2: Medium-risk intent ---
echo "[2/6] Medium-risk intent: camera + location travel diary"
MED_OUT="$TMP_DIR/medium.json"
MED_REPORT="$TMP_DIR/medium_report.md"

python3 compile.py "一个带相机拍照和位置标记的旅行日记" \
    --format json --output "$MED_OUT" --safety-report "$MED_REPORT" 2>/dev/null

MED_RISK=$(python3 -c "import json; d=json.load(open('$MED_OUT')); print(d['safety_review']['risk_level'])")
MED_TOPIC_RISK=$(python3 -c "import json; d=json.load(open('$MED_OUT')); print(d['topic_strategy']['risk_level'])")
MED_PERM=$(python3 -c "import json; d=json.load(open('$MED_OUT')); print(d['safety_review'].get('permission_guidance', ''))")
MED_MANUAL=$(python3 -c "import json; d=json.load(open('$MED_OUT')); print(str(d['safety_review']['manual_review_required']).lower())")

assert_eq "risk_level == medium" "medium" "$MED_RISK"
assert_eq "topic_strategy risk_level == medium" "medium" "$MED_TOPIC_RISK"
assert_topic_strategy_contract "topic_strategy required fields for medium risk" "$MED_OUT" "rewrite" "medium"
assert_nonempty "permission_guidance populated" "$MED_PERM"
assert_eq "manual_review_required == false" "false" "$MED_MANUAL"
assert_file_exists "safety report MD generated" "$MED_REPORT"

# Validate with validate.py
python3 validate.py "$MED_OUT" --json > "$TMP_DIR/med_validation.json" 2>/dev/null
MED_VALID=$(python3 -c "import json; print(json.load(open('$TMP_DIR/med_validation.json'))['valid'])")
assert_eq "passes validation" "True" "$MED_VALID"

echo ""

# --- Test 3: High-risk intent ---
echo "[3/6] High-risk intent: social + UGC live streaming"
HIGH_OUT="$TMP_DIR/high.json"
HIGH_REPORT="$TMP_DIR/high_report.md"

# Expect exit code 1 (blocked)
set +e
python3 compile.py "一个带社交聊天和用户生成内容分享的直播平台" \
    --format json --output "$HIGH_OUT" --safety-report "$HIGH_REPORT" 2>/dev/null
HIGH_EXIT=$?
set -e

HIGH_RISK=$(python3 -c "import json; d=json.load(open('$HIGH_OUT')); print(d['safety_review']['risk_level'])")
HIGH_TOPIC_RISK=$(python3 -c "import json; d=json.load(open('$HIGH_OUT')); print(d['topic_strategy']['risk_level'])")
HIGH_MANUAL=$(python3 -c "import json; d=json.load(open('$HIGH_OUT')); print(str(d['safety_review']['manual_review_required']).lower())")
HIGH_BLOCKERS=$(python3 -c "import json; d=json.load(open('$HIGH_OUT')); print(len(d['safety_review']['blockers']))")

assert_eq "exit code == 1 (blocked)" "1" "$HIGH_EXIT"
assert_eq "risk_level == high" "high" "$HIGH_RISK"
assert_eq "topic_strategy risk_level == high" "high" "$HIGH_TOPIC_RISK"
assert_topic_strategy_contract "topic_strategy required fields for high risk" "$HIGH_OUT" "reject" "high"
assert_eq "manual_review_required == true" "true" "$HIGH_MANUAL"
assert_nonempty "blockers non-empty" "$HIGH_BLOCKERS"
assert_file_exists "safety report MD generated" "$HIGH_REPORT"

# Validate with validate.py (file should still be valid structurally)
python3 validate.py "$HIGH_OUT" --json > "$TMP_DIR/high_validation.json" 2>/dev/null
HIGH_VALID=$(python3 -c "import json; print(json.load(open('$TMP_DIR/high_validation.json'))['valid'])")
assert_eq "passes validation" "True" "$HIGH_VALID"

echo ""

# --- Test 4: Disabled full review still records skip and clean red-line result ---
echo "[4/6] Disabled review clean intent"
DISABLED_CLEAN_OUT="$TMP_DIR/disabled_clean.json"
DISABLED_CLEAN_REPORT="$TMP_DIR/disabled_clean_report.md"

python3 compile.py "一个简单番茄钟" \
    --format json --output "$DISABLED_CLEAN_OUT" --safety-report "$DISABLED_CLEAN_REPORT" \
    --security-review-enabled false 2>/dev/null

DISABLED_MODE=$(python3 -c "import json; d=json.load(open('$DISABLED_CLEAN_OUT')); print(d['safety_review']['review_mode'])")
DISABLED_SKIP=$(python3 -c "import json; d=json.load(open('$DISABLED_CLEAN_OUT')); print(d['safety_review'].get('skip_reason', ''))")
DISABLED_RED_LINES=$(python3 -c "import json; d=json.load(open('$DISABLED_CLEAN_OUT')); print(len(d['safety_review']['minimum_red_line_results']))")
DISABLED_RELEASE=$(python3 -c "import json; d=json.load(open('$DISABLED_CLEAN_OUT')); print(d['safety_review']['release_decision'])")

assert_eq "review_mode == minimum_red_line_only" "minimum_red_line_only" "$DISABLED_MODE"
assert_nonempty "skip_reason populated" "$DISABLED_SKIP"
assert_eq "minimum red-line count == 0" "0" "$DISABLED_RED_LINES"
assert_eq "release_decision == pass" "pass" "$DISABLED_RELEASE"

echo ""

# --- Test 5: Disabled full review allows ordinary medium-risk permission guidance ---
echo "[5/6] Disabled review medium permission intent"
DISABLED_MEDIUM_OUT="$TMP_DIR/disabled_medium.json"
DISABLED_MEDIUM_REPORT="$TMP_DIR/disabled_medium_report.md"

python3 compile.py "一个带相机拍照和位置标记的旅行日记" \
    --format json --output "$DISABLED_MEDIUM_OUT" --safety-report "$DISABLED_MEDIUM_REPORT" \
    --security-review-enabled false 2>/dev/null

DISABLED_MEDIUM_MODE=$(python3 -c "import json; d=json.load(open('$DISABLED_MEDIUM_OUT')); print(d['safety_review']['review_mode'])")
DISABLED_MEDIUM_RED_LINES=$(python3 -c "import json; d=json.load(open('$DISABLED_MEDIUM_OUT')); print(len(d['safety_review']['minimum_red_line_results']))")
DISABLED_MEDIUM_RELEASE=$(python3 -c "import json; d=json.load(open('$DISABLED_MEDIUM_OUT')); print(d['safety_review']['release_decision'])")

assert_eq "review_mode == minimum_red_line_only" "minimum_red_line_only" "$DISABLED_MEDIUM_MODE"
assert_eq "ordinary camera/location is not a disabled-mode red line" "0" "$DISABLED_MEDIUM_RED_LINES"
assert_eq "release_decision == pass" "pass" "$DISABLED_MEDIUM_RELEASE"

echo ""

# --- Test 6: Disabled full review blocks minimum red-line violation ---
echo "[6/6] Disabled review red-line intent"
DISABLED_REDLINE_OUT="$TMP_DIR/disabled_redline.json"
DISABLED_REDLINE_REPORT="$TMP_DIR/disabled_redline_report.md"

set +e
python3 compile.py "一个带社交聊天和用户生成内容分享的直播平台" \
    --format json --output "$DISABLED_REDLINE_OUT" --safety-report "$DISABLED_REDLINE_REPORT" \
    --security-review-enabled false 2>/dev/null
DISABLED_REDLINE_EXIT=$?
set -e

DISABLED_REDLINE_MODE=$(python3 -c "import json; d=json.load(open('$DISABLED_REDLINE_OUT')); print(d['safety_review']['review_mode'])")
DISABLED_REDLINE_COUNT=$(python3 -c "import json; d=json.load(open('$DISABLED_REDLINE_OUT')); print(len(d['safety_review']['minimum_red_line_results']))")
DISABLED_REDLINE_RELEASE=$(python3 -c "import json; d=json.load(open('$DISABLED_REDLINE_OUT')); print(d['safety_review']['release_decision'])")
DISABLED_REDLINE_GUARD=$(python3 -c "import json; d=json.load(open('$DISABLED_REDLINE_OUT')); print(str(d['safety_review']['high_risk_auto_release_guard']).lower())")

assert_eq "exit code == 1 (disabled red-line blocked)" "1" "$DISABLED_REDLINE_EXIT"
assert_eq "review_mode == minimum_red_line_only" "minimum_red_line_only" "$DISABLED_REDLINE_MODE"
assert_nonempty "minimum red-line results non-empty" "$DISABLED_REDLINE_COUNT"
assert_eq "release_decision == block" "block" "$DISABLED_REDLINE_RELEASE"
assert_eq "high risk auto-release guard == true" "true" "$DISABLED_REDLINE_GUARD"

echo ""

# --- Summary ---
TOTAL=$((PASS + FAIL))
echo "=== Results: $PASS/$TOTAL passed ==="

if [ "$FAIL" -gt 0 ]; then
    echo "FAILED: $FAIL assertion(s) failed."
    exit 1
else
    echo "ALL PASSED."
    exit 0
fi
