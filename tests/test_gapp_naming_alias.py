#!/usr/bin/env python3
"""Focused readback for 巨风灵光 naming and the gapp legacy alias."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def load_gapp_module():
    path = REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py"
    spec = importlib.util.spec_from_file_location("gapp_module", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def assert_help(text: str) -> None:
    assert "usage: gapp" in text, text
    assert "巨风灵光" in text, text
    assert "legacy/engineering alias" in text, text


def main() -> int:
    gapp = load_gapp_module()
    parser = gapp.build_parser()
    assert parser.prog == "gapp", parser.prog
    assert_help(parser.format_help())

    for wrapper in [REPO_ROOT / "bin" / "gapp", REPO_ROOT / "gapp"]:
        result = subprocess.run(
            [str(wrapper), "--help"],
            cwd=REPO_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, (wrapper, result.returncode, result.stderr)
        assert_help(result.stdout + result.stderr)

    readback_paths = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "docs" / "governance.md",
        REPO_ROOT / "skills" / "flutter-app-generator" / "SKILL.md",
        REPO_ROOT / "skills" / "flutter-app-generator" / "gapp.py",
        REPO_ROOT / "skills" / "flutter-appspec-compiler" / "SKILL.md",
    ]
    for path in readback_paths:
        text = path.read_text(encoding="utf-8")
        assert "巨风灵光" in text, (path, text[:300])

    for path in readback_paths:
        text = path.read_text(encoding="utf-8")
        old_name = "自动化 Flutter" + " 应用生成器"
        assert old_name not in text, (path, text[:300])

    print("gapp naming alias readback PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
