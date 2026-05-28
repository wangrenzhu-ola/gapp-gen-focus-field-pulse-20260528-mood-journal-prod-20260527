#!/usr/bin/env python3
"""
Flutter Visual Acceptance Gate (P6)

Performs source-code-based visual quality checks on generated main.dart.
Outputs a structured verdict (PASS/WARN) with per-check scoring.

Usage:
    python visual_check.py <main_dart_path> [--output PATH] [--json]
"""
import argparse
import json
import re
import sys
from pathlib import Path


def check_hero_presence(source: str) -> dict:
    """Check for hero card / gradient presence."""
    patterns = [r"LinearGradient", r"Hero\(", r"headlineSmall.*onPrimary", r"BoxDecoration"]
    matches = sum(1 for p in patterns if re.search(p, source))
    passed = matches >= 1
    return {
        "name": "hero_presence",
        "passed": passed,
        "detail": f"Found {matches} hero/gradient indicators",
    }


def check_kpi_density(source: str) -> dict:
    """Check for KPI card density (multiple Card widgets in home section)."""
    card_count = len(re.findall(r"\bCard\(", source))
    passed = card_count >= 2
    return {
        "name": "kpi_density",
        "passed": passed,
        "detail": f"Found {card_count} Card widgets (threshold: 2)",
    }


def check_domain_items(source: str) -> dict:
    """Check for sample data list items."""
    # Look for map literals in list context or item count
    item_patterns = [
        re.findall(r"'title':\s*'[^']+'", source),
        re.findall(r'"title":\s*"[^"]+"', source),
    ]
    total_items = sum(len(p) for p in item_patterns)
    passed = total_items >= 3
    return {
        "name": "domain_items",
        "passed": passed,
        "detail": f"Found {total_items} domain data items (threshold: 3)",
    }


def check_visual_layers(source: str) -> dict:
    """Check for distinct color references."""
    color_refs = set()
    # Color(0xFF...) patterns
    color_refs.update(re.findall(r"Color\(0x[0-9A-Fa-f]+\)", source))
    # colorScheme.X references
    color_refs.update(re.findall(r"colorScheme\.\w+", source))
    # Colors.X references
    color_refs.update(re.findall(r"Colors\.\w+", source))
    passed = len(color_refs) >= 3
    return {
        "name": "visual_layers",
        "passed": passed,
        "detail": f"Found {len(color_refs)} distinct color references (threshold: 3)",
    }


def check_multi_page(source: str) -> dict:
    """Check for multi-page navigation."""
    has_nav = bool(re.search(r"NavigationBar|BottomNavigationBar|TabBar", source))
    has_indexed_stack = bool(re.search(r"IndexedStack|PageView|TabBarView", source))
    passed = has_nav or has_indexed_stack
    return {
        "name": "multi_page",
        "passed": passed,
        "detail": f"NavigationBar: {has_nav}, IndexedStack/PageView: {has_indexed_stack}",
    }


def check_copy_quality(source: str) -> dict:
    """Check for placeholder/demo text."""
    bad_patterns = [
        r"Lorem\s+ipsum",
        r"TODO",
        r"'Add item\.\.\.'",
        r"placeholder",
        r"FIXME",
    ]
    found = []
    for p in bad_patterns:
        if re.search(p, source, re.IGNORECASE):
            found.append(p)
    passed = len(found) == 0
    return {
        "name": "copy_quality",
        "passed": passed,
        "detail": f"Placeholder patterns found: {found}" if found else "No placeholder text detected",
    }


def run_visual_check(main_dart_path: str) -> dict:
    """Run all visual quality checks on main.dart. Returns report dict."""
    source = Path(main_dart_path).read_text(encoding="utf-8")

    checks = [
        check_hero_presence(source),
        check_kpi_density(source),
        check_domain_items(source),
        check_visual_layers(source),
        check_multi_page(source),
        check_copy_quality(source),
    ]

    score = sum(1 for c in checks if c["passed"])
    max_score = len(checks)

    if score >= 5:
        verdict = "PASS"
    elif score >= 3:
        verdict = "WARN"
    else:
        verdict = "FAIL"

    report = {
        "verdict": verdict,
        "score": score,
        "max_score": max_score,
        "checks": checks,
        "source_lines": len(source.splitlines()),
        "recommendations": [
            c["name"] for c in checks if not c["passed"]
        ],
    }
    return report


def main():
    parser = argparse.ArgumentParser(description="Flutter Visual Quality Gate (P6)")
    parser.add_argument("main_dart", help="Path to generated lib/main.dart")
    parser.add_argument("--output", "-o", help="Write report JSON to file")
    parser.add_argument("--json", action="store_true", help="Print JSON to stdout")
    args = parser.parse_args()

    path = Path(args.main_dart)
    if not path.exists():
        print(f"ERROR: File not found: {path}", file=sys.stderr)
        sys.exit(2)

    report = run_visual_check(str(path))

    if args.output:
        Path(args.output).write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"Report written to {args.output}", file=sys.stderr)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"[{report['verdict']}] Visual Quality Score: {report['score']}/{report['max_score']}")
        for check in report["checks"]:
            status = "PASS" if check["passed"] else "FAIL"
            print(f"  [{status}] {check['name']}: {check['detail']}")
        if report["recommendations"]:
            print(f"  Recommendations: improve {', '.join(report['recommendations'])}")

    sys.exit(0)


if __name__ == "__main__":
    main()
