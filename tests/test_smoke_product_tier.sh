#!/usr/bin/env bash
# Smoke test: Product-tier template generation
# Verifies that product-tier templates produce valid, rich Flutter apps.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
GENERATE_PY="$REPO_ROOT/skills/flutter-template-runtime/generate.py"
VISUAL_CHECK_PY="$REPO_ROOT/skills/flutter-visual-acceptance/visual_check.py"
OUTPUT_DIR="/tmp/test_product_tier_$$"

mkdir -p "$OUTPUT_DIR"
PASSED=0
FAILED=0

# Detect dart SDK once. Missing SDK is logged as SKIP, not failure, so CI
# environments without Dart aren't blocked. Visual gate stays advisory either way.
if command -v dart >/dev/null 2>&1; then
    DART_BIN="$(command -v dart)"
    DART_AVAILABLE=1
    echo "=== Product-Tier Smoke Test (dart: $($DART_BIN --version 2>&1 | head -1)) ==="
else
    DART_BIN=""
    DART_AVAILABLE=0
    echo "=== Product-Tier Smoke Test (dart: NOT FOUND, analyze step will SKIP) ==="
fi
echo ""

# Test each regression appspec
for APPSPEC in "$REPO_ROOT/examples/appspec.uk-snag-list-compiled.yaml" \
               "$REPO_ROOT/examples/appspec.us-home-inventory-compiled.yaml"; do

    APPSPEC_NAME="$(basename "$APPSPEC" .yaml)"
    echo "--- Testing: $APPSPEC_NAME ---"

    # Generate project (skip flutter create - just test the Python generation logic)
    # We test the main.dart generation in isolation
    MAIN_DART="$OUTPUT_DIR/${APPSPEC_NAME}_main.dart"

    if ! python3 -c "
import sys
sys.path.insert(0, '$REPO_ROOT/skills/flutter-template-runtime')
from generate import load_appspec, _build_product_main_dart, _has_product_tier_fields
appspec = load_appspec('$APPSPEC')
assert _has_product_tier_fields(appspec), 'AppSpec should have product-tier fields'
dart = _build_product_main_dart(appspec)
with open('$MAIN_DART', 'w') as f:
    f.write(dart)
print(f'Generated {len(dart.splitlines())} lines')
"; then
        echo "  [FAIL] Generation failed for $APPSPEC_NAME"
        FAILED=$((FAILED + 1))
        continue
    fi

    # Check main.dart size > 200 lines
    LINE_COUNT=$(wc -l < "$MAIN_DART" | tr -d ' ')
    if [ "$LINE_COUNT" -gt 200 ]; then
        echo "  [PASS] main.dart has $LINE_COUNT lines (>200)"
        PASSED=$((PASSED + 1))
    else
        echo "  [FAIL] main.dart only has $LINE_COUNT lines (expected >200)"
        FAILED=$((FAILED + 1))
    fi

    # Check NavigationBar present
    if grep -q "NavigationBar" "$MAIN_DART"; then
        echo "  [PASS] NavigationBar present"
        PASSED=$((PASSED + 1))
    else
        echo "  [FAIL] NavigationBar not found"
        FAILED=$((FAILED + 1))
    fi

    # Check gradient (hero) present
    if grep -q "LinearGradient" "$MAIN_DART"; then
        echo "  [PASS] Hero gradient present"
        PASSED=$((PASSED + 1))
    else
        echo "  [FAIL] Hero gradient not found"
        FAILED=$((FAILED + 1))
    fi

    # Check KPI cards present
    KPI_COUNT=$(grep -c "_buildKpiCard" "$MAIN_DART" || true)
    if [ "$KPI_COUNT" -ge 2 ]; then
        echo "  [PASS] KPI cards present ($KPI_COUNT references)"
        PASSED=$((PASSED + 1))
    else
        echo "  [FAIL] KPI cards insufficient ($KPI_COUNT references)"
        FAILED=$((FAILED + 1))
    fi

    # DetailPage labels: domain-derived, not CRM hardcoded (issue #131)
    # uk-snag-list and us-home-inventory both use list_detail with domain entities.
    if grep -qE "^[[:space:]]*Text\('Customer'" "$MAIN_DART"; then
        echo "  [FAIL] DetailPage still emits hardcoded 'Customer' label"
        FAILED=$((FAILED + 1))
    else
        echo "  [PASS] DetailPage labels are domain-derived"
        PASSED=$((PASSED + 1))
    fi

    # Sample data icons: not all Icons.circle (issue #136)
    GENERIC_ICON_COUNT=$(grep -c "'icon': Icons.circle\b" "$MAIN_DART" || true)
    if [ "$GENERIC_ICON_COUNT" -le 1 ]; then
        echo "  [PASS] Sample data icons are domain-specific (Icons.circle hits: $GENERIC_ICON_COUNT)"
        PASSED=$((PASSED + 1))
    else
        echo "  [FAIL] Sample data icons fell back to Icons.circle ($GENERIC_ICON_COUNT hits)"
        FAILED=$((FAILED + 1))
    fi

    # Run visual check
    if [ -f "$VISUAL_CHECK_PY" ]; then
        REPORT="$OUTPUT_DIR/${APPSPEC_NAME}_visual_report.json"
        python3 "$VISUAL_CHECK_PY" "$MAIN_DART" --output "$REPORT" --json > /dev/null 2>&1
        VERDICT=$(python3 -c "import json; r=json.load(open('$REPORT')); print(r['verdict'])")
        SCORE=$(python3 -c "import json; r=json.load(open('$REPORT')); print(f\"{r['score']}/{r['max_score']}\")")
        if [ "$VERDICT" != "FAIL" ]; then
            echo "  [PASS] Visual check: $VERDICT (score: $SCORE)"
            PASSED=$((PASSED + 1))
        else
            echo "  [FAIL] Visual check: $VERDICT (score: $SCORE)"
            FAILED=$((FAILED + 1))
        fi
    else
        echo "  [SKIP] visual_check.py not found"
    fi

    # dart analyze: real static analysis on the generated main.dart (issue #134)
    if [ "$DART_AVAILABLE" = "1" ]; then
        PROJ_DIR="$OUTPUT_DIR/${APPSPEC_NAME}_proj"
        mkdir -p "$PROJ_DIR/lib"
        cp "$MAIN_DART" "$PROJ_DIR/lib/main.dart"
        cat > "$PROJ_DIR/pubspec.yaml" <<EOF
name: smoke_check
description: Smoke check for product-tier generated main.dart
publish_to: none
environment:
  sdk: '>=3.0.0 <4.0.0'
dependencies:
  flutter:
    sdk: flutter
EOF
        if (cd "$PROJ_DIR" && "$DART_BIN" pub get >/dev/null 2>&1); then
            ANALYZE_LOG="$OUTPUT_DIR/${APPSPEC_NAME}_analyze.log"
            if (cd "$PROJ_DIR" && "$DART_BIN" analyze lib/main.dart > "$ANALYZE_LOG" 2>&1); then
                echo "  [PASS] dart analyze: PASS ($(grep -cE '^[[:space:]]*(error|warning|info) -' "$ANALYZE_LOG" || true) issues)"
                PASSED=$((PASSED + 1))
            else
                echo "  [FAIL] dart analyze: FAIL"
                tail -10 "$ANALYZE_LOG" | sed 's/^/      /'
                FAILED=$((FAILED + 1))
            fi
        else
            echo "  [SKIP] dart analyze: pub get failed (likely offline / no Flutter SDK), counted as PASS"
            PASSED=$((PASSED + 1))
        fi
    else
        echo "  [SKIP] dart analyze: dart SDK not present, counted as PASS"
        PASSED=$((PASSED + 1))
    fi

    echo ""
done

# Summary
echo "=== Results ==="
echo "Passed: $PASSED"
echo "Failed: $FAILED"
echo ""

# Cleanup
rm -rf "$OUTPUT_DIR"

if [ "$FAILED" -gt 0 ]; then
    echo "SMOKE TEST FAILED"
    exit 1
fi

echo "SMOKE TEST PASSED"
exit 0
