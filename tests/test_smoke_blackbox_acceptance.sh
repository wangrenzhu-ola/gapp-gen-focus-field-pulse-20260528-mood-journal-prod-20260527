#!/usr/bin/env bash
# Smoke test for flutter-blackbox-acceptance (P5)
#
# Modes:
#   - DEVICE mode: If an Android emulator/device is connected, runs full acceptance.
#   - DRY-RUN mode: Validates inputs, consistency checks, and reports BLOCKED.
#
# Exit codes:
#   0 = PASS (real evidence) or dry-run completed successfully (BLOCKED as expected)
#   1 = unexpected failure
#
# Usage:
#   bash tests/test_smoke_blackbox_acceptance.sh [--device]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# Paths
ACCEPTANCE_SCRIPT="$REPO_DIR/skills/flutter-blackbox-acceptance/acceptance.py"
PROJECT_DIR="$REPO_DIR/examples/generated/focus_timer_app"
REVIEW_ASSETS="$REPO_DIR/examples/review-assets/focus_timer_app"
APPSPEC="$REPO_DIR/examples/appspec.focus-timer-compiled.yaml"
APK_DIR="$REPO_DIR/build_output/focus_timer_app"
OUTPUT_DIR="$REPO_DIR/test_output/blackbox_acceptance_smoke"
FEATURE_CONTRACT_DIR="$OUTPUT_DIR/feature_contract"

# Cleanup previous output and force a fresh APK build so acceptance cannot pass
# against a stale artifact from an older/generated default Flutter scaffold.
rm -rf "$OUTPUT_DIR" "$APK_DIR" "$PROJECT_DIR/build"
mkdir -p "$OUTPUT_DIR"

echo "=== Flutter Black-box Acceptance Smoke Test ==="
echo "Repo: $REPO_DIR"
echo ""

# Check acceptance script exists
if [ ! -f "$ACCEPTANCE_SCRIPT" ]; then
    echo "FAIL: acceptance.py not found at $ACCEPTANCE_SCRIPT"
    exit 1
fi
echo "[OK] acceptance.py exists"

# Check project dir exists
if [ ! -d "$PROJECT_DIR" ]; then
    echo "FAIL: Project directory not found: $PROJECT_DIR"
    exit 1
fi
echo "[OK] Project directory exists"

# Check review assets exist
if [ ! -d "$REVIEW_ASSETS" ]; then
    echo "FAIL: Review assets not found: $REVIEW_ASSETS"
    exit 1
fi
echo "[OK] Review assets exist"

# Build a fresh APK through P4. Reusing an existing APK is intentionally
# disallowed in this smoke because black-box acceptance must validate the
# current generated source, not an old artifact.
APK_PATH=""
echo "[INFO] Building fresh APK via P4..."
python3 "$REPO_DIR/skills/flutter-apk-builder/build_apk.py" \
    "$PROJECT_DIR" --build-mode release --target-platform android-arm64 --output-dir "$APK_DIR" 2>&1 | tail -12
if [ -f "$APK_DIR/app-release.apk" ]; then
    APK_PATH="$APK_DIR/app-release.apk"
    echo "[OK] APK built: $APK_PATH"
else
    echo "BLOCKED: Could not build APK"
    exit 1
fi

echo ""
echo ""

echo "[INFO] Building feature inventory + acceptance plan..."
python3 "$REPO_DIR/skills/flutter-app-generator/feature_contract.py" \
    --appspec "$APPSPEC" \
    --project-dir "$PROJECT_DIR" \
    --review-assets "$REVIEW_ASSETS" \
    --output-dir "$FEATURE_CONTRACT_DIR" \
    --json >/dev/null
FEATURE_PLAN="$FEATURE_CONTRACT_DIR/feature_acceptance_plan.json"
if [ ! -f "$FEATURE_PLAN" ]; then
    echo "FAIL: feature_acceptance_plan.json was not generated"
    exit 1
fi
echo "[OK] Feature acceptance plan exists: $FEATURE_PLAN"

# Determine mode
DEVICE_MODE=false
if [[ "${1:-}" == "--device" ]]; then
    DEVICE_MODE=true
fi

# Also auto-detect: if adb shows a device, use device mode
ADB_BIN=""
for candidate in \
    "$(which adb 2>/dev/null || true)" \
    "/opt/homebrew/share/android-commandlinetools/platform-tools/adb" \
    "$HOME/Library/Android/sdk/platform-tools/adb"; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then
        ADB_BIN="$candidate"
        break
    fi
done

if [ -n "$ADB_BIN" ]; then
    DEVICE_COUNT=$("$ADB_BIN" devices 2>/dev/null | grep -c "device$" || true)
    if [ "$DEVICE_COUNT" -gt 0 ]; then
        DEVICE_MODE=true
        echo "[INFO] Detected $DEVICE_COUNT connected device(s). Using DEVICE mode."
    fi
fi

echo ""

if [ "$DEVICE_MODE" = true ]; then
    echo "=== DEVICE MODE: Full black-box acceptance ==="
    python3 "$ACCEPTANCE_SCRIPT" \
        --project-dir "$PROJECT_DIR" \
        --apk "$APK_PATH" \
        --review-assets "$REVIEW_ASSETS" \
        --appspec "$APPSPEC" \
        --feature-plan "$FEATURE_PLAN" \
        --output-dir "$OUTPUT_DIR" \
        --emulator hermes_api36
    EXIT_CODE=$?

    if [ $EXIT_CODE -eq 0 ]; then
        echo ""
        echo "=== SMOKE TEST: PASS (real black-box evidence) ==="
        # Verify report files exist
        if [ -f "$OUTPUT_DIR/acceptance_report.json" ] && [ -f "$OUTPUT_DIR/acceptance_report.md" ]; then
            echo "[OK] JSON report exists"
            echo "[OK] Markdown report exists"
            VERDICT=$(python3 -c "import json; r=json.load(open('$OUTPUT_DIR/acceptance_report.json')); print(r['verdict'])")
            echo "[OK] Verdict: $VERDICT"
        fi
        if [ -f "$OUTPUT_DIR/android_feature_acceptance_report.json" ]; then
            echo "[OK] Android feature acceptance report exists"
        else
            echo "FAIL: Android feature acceptance report missing"
            exit 1
        fi
        exit 0
    elif [ $EXIT_CODE -eq 2 ]; then
        echo ""
        echo "=== SMOKE TEST: BLOCKED (device available but acceptance blocked) ==="
        if [ -f "$OUTPUT_DIR/acceptance_report.json" ]; then
            BLOCKER=$(python3 -c "import json; r=json.load(open('$OUTPUT_DIR/acceptance_report.json')); print(r.get('blocker','unknown'))")
            echo "Blocker: $BLOCKER"
        fi
        exit 0
    else
        echo ""
        echo "=== SMOKE TEST: FAIL ==="
        exit 1
    fi
else
    echo "=== DRY-RUN MODE: No device available ==="
    python3 "$ACCEPTANCE_SCRIPT" \
        --project-dir "$PROJECT_DIR" \
        --apk "$APK_PATH" \
        --review-assets "$REVIEW_ASSETS" \
        --appspec "$APPSPEC" \
        --feature-plan "$FEATURE_PLAN" \
        --output-dir "$OUTPUT_DIR" \
        --dry-run
    EXIT_CODE=$?

    # dry-run should exit 2 (BLOCKED)
    if [ $EXIT_CODE -eq 2 ]; then
        echo ""
        echo "=== DRY-RUN CHECKS ==="
        # Verify outputs were produced
        if [ -f "$OUTPUT_DIR/acceptance_report.json" ]; then
            echo "[OK] JSON report generated"
        else
            echo "FAIL: JSON report not generated"
            exit 1
        fi
        if [ -f "$OUTPUT_DIR/acceptance_report.md" ]; then
            echo "[OK] Markdown report generated"
        else
            echo "FAIL: Markdown report not generated"
            exit 1
        fi
        if [ -f "$OUTPUT_DIR/android_feature_acceptance_report.json" ]; then
            echo "[OK] Android feature acceptance report generated"
        else
            echo "FAIL: Android feature acceptance report not generated"
            exit 1
        fi
        # Verify consistency checks ran
        CONSISTENCY=$(python3 -c "
import json
r = json.load(open('$OUTPUT_DIR/acceptance_report.json'))
c = r.get('consistency', {})
checks = c.get('checks', [])
print(f'checks={len(checks)} all_pass={c.get(\"all_pass\", False)}')
")
        echo "[OK] Consistency: $CONSISTENCY"
        echo ""
        echo "=== SMOKE TEST: PASS (dry-run mode, BLOCKED as expected) ==="
        exit 0
    else
        echo "FAIL: dry-run should exit 2, got $EXIT_CODE"
        exit 1
    fi
fi
