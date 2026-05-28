#!/usr/bin/env python3
"""Smoke test for Story #51 EvidencePack golden parity."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
VALIDATOR_PATH = REPO_ROOT / "docs" / "evidence-pack" / "issue-51" / "validate.py"
PACK_PATH = REPO_ROOT / "docs" / "evidence-pack" / "issue-51" / "evidence-packs" / "gs-utility-evidence-pack.json"


def test_gs_utility_evidence_pack_validates():
    spec = importlib.util.spec_from_file_location("issue_51_evidence_pack_validate", VALIDATOR_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main() == 0


def test_gs_utility_evidence_pack_uses_contract_enum_and_traceable_assets():
    pack = json.loads(PACK_PATH.read_text(encoding="utf-8"))
    assert pack["overall_result"] in {"pass", "fail", "blocked", "not_run"}

    asset_ref = pack["artifact_refs"]["assets"][0]
    manifest_path = REPO_ROOT / asset_ref["path"]
    asset_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert asset_manifest["verdict"] == "ready"
    assert asset_manifest["counts"]["icon"] >= 1
    assert asset_manifest["counts"]["launch_image"] >= 1
    assert asset_manifest["counts"]["runtime_store_screenshot"] >= 4
    for entry in asset_manifest["assets"]:
        for key in ["path", "sha256", "size", "dimensions", "source", "role"]:
            assert key in entry, entry
        assert entry["sha256"]
        assert entry["size"] > 0
        assert entry["dimensions"]["width"] > 0
        assert entry["dimensions"]["height"] > 0


if __name__ == "__main__":
    test_gs_utility_evidence_pack_validates()
    test_gs_utility_evidence_pack_uses_contract_enum_and_traceable_assets()
    print("PASS: Story #51 EvidencePack smoke")
