#!/usr/bin/env bash
# Smoke test for flutter-apk-builder skill.
# Builds the example focus_timer_app and verifies APK artifact + metadata.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
FOCUS_APP="$PROJECT_ROOT/examples/generated/focus_timer_app"
OUTPUT_DIR="$PROJECT_ROOT/build_output/focus_timer_app"

FLUTTER_BIN="${FLUTTER_BIN:-flutter}"

echo "=== Flutter APK Builder Smoke Test ==="
echo "Project: $FOCUS_APP"
echo "Output:  $OUTPUT_DIR"
echo ""

# Check flutter is available
if ! command -v "$FLUTTER_BIN" &>/dev/null; then
    echo "BLOCKER: flutter binary not found at '$FLUTTER_BIN'"
    echo "Install Flutter SDK or set FLUTTER_BIN env var."
    exit 1
fi

echo "Flutter version:"
$FLUTTER_BIN --version
echo ""

# Run build
python3 "$PROJECT_ROOT/skills/flutter-apk-builder/build_apk.py" \
    "$FOCUS_APP" \
    --flutter "$FLUTTER_BIN" \
    --build-mode release \
    --target-platform android-arm64 \
    --output-dir "$OUTPUT_DIR" \
    --json

BUILD_EXIT=$?

if [ $BUILD_EXIT -ne 0 ]; then
    echo ""
    echo "SMOKE TEST BLOCKED: build exited with code $BUILD_EXIT"
    echo "See $OUTPUT_DIR/build.log and $OUTPUT_DIR/build_metadata.json for details."
    exit $BUILD_EXIT
fi

# Verify outputs
echo ""
echo "=== Verifying outputs ==="

if [ ! -f "$OUTPUT_DIR/build_metadata.json" ]; then
    echo "FAIL: build_metadata.json not found"
    exit 1
fi

# Check metadata has required fields
python3 -c "
import json, sys
meta = json.load(open('$OUTPUT_DIR/build_metadata.json'))
required = ['sha256', 'size_bytes', 'build_mode', 'apk_path', 'status']
missing = [k for k in required if k not in meta]
if missing:
    print(f'FAIL: metadata missing fields: {missing}')
    sys.exit(1)
if meta['status'] != 'success':
    print(f'FAIL: build status is {meta[\"status\"]}')
    sys.exit(1)
if meta['build_mode'] != 'release':
    print(f'FAIL: build_mode is {meta["build_mode"]}')
    sys.exit(1)
if meta.get('target_platform') != 'android-arm64':
    print(f'FAIL: target_platform is {meta.get("target_platform")}')
    sys.exit(1)
print(f'OK: APK={meta[\"size_mb\"]}MB sha256={meta[\"sha256\"][:16]}...')
"

# Check APK exists
APK_FILE=$(python3 -c "import json; print(json.load(open('$OUTPUT_DIR/build_metadata.json'))['apk_path'])")
if [ ! -f "$APK_FILE" ]; then
    echo "FAIL: APK file not found at $APK_FILE"
    exit 1
fi

# Check build log exists and has no secrets
if [ ! -f "$OUTPUT_DIR/build.log" ]; then
    echo "FAIL: build.log not found"
    exit 1
fi

if grep -qi "password\|keystore\|key\.properties" "$OUTPUT_DIR/build.log"; then
    echo "FAIL: build.log contains potential secrets"
    exit 1
fi

echo ""
echo "=== SMOKE TEST PASSED ==="
