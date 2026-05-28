#!/usr/bin/env python3
"""Regression tests for Issue #91 full-chain package alignment audit."""

from __future__ import annotations

import importlib.util
import json
import struct
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT_PATH = REPO_ROOT / "scripts" / "package_alignment_audit.py"


def load_module():
    spec = importlib.util.spec_from_file_location("package_alignment_audit", AUDIT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_png(path: Path, width: int = 1206, height: int = 2622) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"\x00" + (b"\xff\xff\xff" * width)
    compressed = zlib.compress(raw * height)
    content = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    path.write_bytes(content)


def add_screenshots(root: Path) -> None:
    (root / "ios_screenshots").mkdir(parents=True, exist_ok=True)
    for role in ["dashboard", "agenda", "packing", "expenses"]:
        write_png(root / "ios_screenshots" / f"01_{role}.png")


def add_source(root: Path) -> None:
    for role in ["dashboard", "agenda", "packing", "expenses"]:
        d = root / "lib" / role
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{role}_screen.dart").write_text(
            f"class {role.title()}Screen {{ final service = WorkTripService(); }}\n"
            "class WorkTripService { void load() {} }\n",
            encoding="utf-8",
        )
    for rel, text in {
        "lib/domain/trip_model.dart": "class TripModel { final String agenda; final String packing; final String expenses; TripModel(this.agenda,this.packing,this.expenses); }",
        "lib/services/trip_service.dart": "class TripService { void syncExpenses() {} void preparePacking() {} }",
        "lib/providers/trip_provider.dart": "class TripProvider { final state = {}; }",
        "test/package_smoke_test.dart": "void main() { /* smoke test hook */ }",
    }.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def add_product_docs(root: Path) -> None:
    docs = {
        "docs/prd.md": "# PRD WorkTrip Companion\nDashboard Agenda Packing Expenses for travel productivity.",
        "docs/feature_matrix.md": "# Feature matrix\nDashboard | Agenda | Packing | Expenses role_coverage.",
        "docs/implementation_blueprint.md": "# Implementation blueprint\nModular source, providers, services, models.",
        "docs/test_matrix.md": "# Test matrix\nSmoke, package audit, screenshot roles, build evidence.",
        "docs/delivery_checklist.md": "# Delivery checklist\nRun flutter analyze, flutter build ios, bind screenshots.",
        "docs/compliance_material_tracker.md": "# Compliance material tracker\nreview_assets, permissions_privacy, store listing, screenshot bindings.",
    }
    for rel, text in docs.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def add_review_and_manifest(root: Path, *, stale: bool = False) -> None:
    (root / "review_assets").mkdir(parents=True, exist_ok=True)
    store = "Pomodoro timer for Android and Google Play." if stale else "WorkTrip Companion covers trip dashboard, agenda planning, packing checklist, and expenses reimbursement."
    (root / "review_assets" / "store_listing.md").write_text(store, encoding="utf-8")
    (root / "review_assets" / "icon_spec.md").write_text("Travel briefcase route icon for WorkTrip.", encoding="utf-8")
    (root / "review_assets" / "permissions_privacy.md").write_text("Travel expense receipt import privacy notes.", encoding="utf-8")
    (root / "delivery_manifest.json").write_text(
        json.dumps(
            {
                "status": "pass",
                "run_id": "issue91-fixture-run",
                "source_hash": "e6c4db2",
                "display_name": "WorkTrip Companion",
                "bundle_id": "com.jufeng.preview.worktripCompanion",
                "flutter_analyze": {"exit_code": 0, "log": "logs/analyze.log"},
                "flutter_build_ios_no_codesign": {"exit_code": 0, "log": "logs/build-ios.log"},
                "screenshots": [{"role": role, "sha256": role * 16} for role in ["dashboard", "agenda", "packing", "expenses"]],
            }
        ),
        encoding="utf-8",
    )


def make_complete_artifact(tmp_path: Path) -> Path:
    root = tmp_path / "complete"
    add_screenshots(root)
    add_source(root)
    add_product_docs(root)
    add_review_and_manifest(root)
    return root


def blocker_codes(report):
    return {item["code"] for item in report["blockers"]}


def test_complete_source_docs_evidence_package_passes(tmp_path):
    module = load_module()
    report = module.build_alignment_report(make_complete_artifact(tmp_path), "complete")
    assert report["status"] == "pass"
    assert report["contracts"]["PackagePipeline"]["status"] == "pass"
    assert report["contracts"]["EvidencePack"]["screenshot_count"] == 4
    assert report["blocker_count"] == 0


def test_screenshot_only_preview_blocks_for_thin_source_and_docs(tmp_path):
    module = load_module()
    root = tmp_path / "screenshot_only"
    add_screenshots(root)
    add_review_and_manifest(root)
    (root / "README.md").write_text("Dashboard Agenda Packing Expenses WorkTrip", encoding="utf-8")
    report = module.build_alignment_report(root, "screenshot-only")
    codes = blocker_codes(report)
    assert report["status"] == "blocked"
    assert "source_repo_too_thin" in codes
    assert "product_docs_incomplete" in codes


def test_rich_source_docs_without_screenshots_is_still_blocked(tmp_path):
    module = load_module()
    root = tmp_path / "rich_no_screenshots"
    add_source(root)
    add_product_docs(root)
    add_review_and_manifest(root)
    report = module.build_alignment_report(root, "rich-no-screenshots")
    codes = blocker_codes(report)
    assert report["status"] == "blocked"
    assert "missing_four_screenshot_preview" in codes
    assert "simulator_screenshot_count_too_low" in codes


def test_stale_review_assets_block_even_with_full_source_docs_and_screenshots(tmp_path):
    module = load_module()
    root = make_complete_artifact(tmp_path)
    add_review_and_manifest(root, stale=True)
    report = module.build_alignment_report(root, "stale")
    codes = blocker_codes(report)
    assert report["status"] == "blocked"
    assert "stale_asset_terms" in codes or "stale_review_asset_domain" in codes


if __name__ == "__main__":
    import tempfile

    tests = [
        test_complete_source_docs_evidence_package_passes,
        test_screenshot_only_preview_blocks_for_thin_source_and_docs,
        test_rich_source_docs_without_screenshots_is_still_blocked,
        test_stale_review_assets_block_even_with_full_source_docs_and_screenshots,
    ]
    for test in tests:
        with tempfile.TemporaryDirectory() as d:
            test(Path(d))
    print("PASS: issue91 package alignment audit tests")
