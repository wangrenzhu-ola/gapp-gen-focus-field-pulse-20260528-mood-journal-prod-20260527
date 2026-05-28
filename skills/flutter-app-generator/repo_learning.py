#!/usr/bin/env python3
"""0-1 /gapp source-repo learning helper.

This is a durable, local, Hermes-native learning path for source repos produced by
/gapp. It does not mutate generator skills or ingest external knowledge bases; it
writes a report that a human or future generator maintainer can use to improve
prompts, templates, tests, and gates.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Iterable

TEXT_SUFFIXES = {
    ".dart", ".yaml", ".yml", ".json", ".md", ".txt", ".xml",
    ".gradle", ".properties", ".kt", ".java", ".swift", ".plist",
}
SOURCE_SUFFIXES = {".dart", ".yaml", ".yml", ".json", ".md", ".xml"}
IGNORE_PARTS = {".git", "build", ".dart_tool", ".gradle", ".idea", "ios/Pods"}
MAX_FILE_BYTES = 350_000
MAX_TOTAL_TEXT_BYTES = 4_000_000

COUNTER_PATTERNS = [
    r"You have pushed the button this many times",
    r"_counter\b",
    r"IncrementCounter",
    r"FloatingActionButton\s*\(",
    r"MyHomePage\b",
    r"Flutter Demo Home Page",
]
PROMPT_LEAK_PATTERNS = [
    r"raw_user_prompt",
    r"user_prompt",
    r"original_prompt",
    r"prompt_text",
    r"参考英国区热门",
    r"自动生成完整 Flutter APK",
    r"Generate (?:a|an) .*app",
    r"/gapp\b",
]
GENERIC_UI_PATTERNS = [
    r"Enter value",
    r"Process\b",
    r"Submit\b",
    r"TODO\b",
    r"Lorem ipsum",
    r"Sample App",
    r"Untitled App",
]
APP_SPEC_NAMES = ("appspec.yaml", "appspec.yml", "AppSpec.yaml", "AppSpec.yml", "gapp_manifest.json")
ACCEPTANCE_NAMES = ("acceptance_report.json", "visual_semantic_verdict.json")


@dataclass
class Finding:
    code: str
    severity: str
    message: str
    files: list[str]
    evidence: list[str]


@dataclass
class ReusableRule:
    id: str
    target: str
    recommendation: str
    evidence: list[str]


def run_git(repo: Path, args: list[str]) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        return completed.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def should_skip(path: Path, root: Path) -> bool:
    parts = set(path.relative_to(root).parts)
    return bool(parts & IGNORE_PARTS)


def iter_text_files(root: Path) -> Iterable[Path]:
    for path in root.rglob("*"):
        if not path.is_file() or should_skip(path, root):
            continue
        if path.suffix in TEXT_SUFFIXES or path.name in APP_SPEC_NAMES or path.name in ACCEPTANCE_NAMES:
            try:
                if path.stat().st_size <= MAX_FILE_BYTES:
                    yield path
            except OSError:
                continue


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def collect_texts(root: Path) -> dict[str, str]:
    texts: dict[str, str] = {}
    total = 0
    for path in iter_text_files(root):
        data = read_text(path)
        total += len(data.encode("utf-8", errors="ignore"))
        if total > MAX_TOTAL_TEXT_BYTES:
            break
        texts[rel(path, root)] = data
    return texts


def collect_texts_at_ref(root: Path, ref: str | None) -> dict[str, str] | None:
    """Collect text files from a git ref without checking it out."""
    if not ref or not git_ref_exists(root, ref):
        return None
    listing = run_git(root, ["ls-tree", "-r", "--name-only", ref])
    if listing is None:
        return None
    texts: dict[str, str] = {}
    total = 0
    for name in listing.splitlines():
        path = Path(name)
        if set(path.parts) & IGNORE_PARTS:
            continue
        if not (path.suffix in TEXT_SUFFIXES or path.name in APP_SPEC_NAMES or path.name in ACCEPTANCE_NAMES):
            continue
        blob = run_git(root, ["show", f"{ref}:{name}"])
        if blob is None:
            continue
        total += len(blob.encode("utf-8", errors="ignore"))
        if total > MAX_TOTAL_TEXT_BYTES:
            break
        if len(blob.encode("utf-8", errors="ignore")) <= MAX_FILE_BYTES:
            texts[name] = blob
    return texts


def grep_patterns(texts: dict[str, str], patterns: list[str]) -> tuple[list[str], list[str]]:
    files: list[str] = []
    evidence: list[str] = []
    for name, text in texts.items():
        for pat in patterns:
            match = re.search(pat, text, flags=re.IGNORECASE | re.MULTILINE)
            if match:
                if name not in files:
                    files.append(name)
                snippet = text[max(0, match.start() - 70): match.end() + 70].replace("\n", " ")
                evidence.append(f"{name}: /{pat}/ -> {snippet[:220]}")
                break
    return files[:20], evidence[:20]


def tokenize_words(value: str) -> set[str]:
    stop = {
        "app", "apps", "the", "and", "with", "for", "from", "that", "this", "user",
        "users", "screen", "screens", "feature", "features", "flutter", "android",
        "ios", "tool", "simple", "smart", "create", "track", "manage", "your",
    }
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", value)}
    return {w for w in words if w not in stop and len(w) >= 3}


def load_json_or_yamlish(path: Path) -> Any:
    text = read_text(path)
    if not text.strip():
        return None
    if path.suffix == ".json":
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
    # Avoid PyYAML dependency: return text for best-effort keyword extraction.
    return text


def discover_specs(root: Path) -> tuple[list[str], set[str]]:
    spec_files: list[str] = []
    keywords: set[str] = set()
    for path in iter_text_files(root):
        lname = path.name.lower()
        if lname in {n.lower() for n in APP_SPEC_NAMES} or "appspec" in lname or "manifest" in lname:
            spec_files.append(rel(path, root))
            data = load_json_or_yamlish(path)
            if isinstance(data, dict):
                keywords |= tokenize_words(json.dumps(data, ensure_ascii=False))
            elif isinstance(data, str):
                keywords |= tokenize_words(data)
    return sorted(set(spec_files)), keywords


def discover_specs_from_texts(texts: dict[str, str]) -> tuple[list[str], set[str]]:
    """Discover AppSpec/manifest keywords from the same snapshot being scanned."""
    spec_files: list[str] = []
    keywords: set[str] = set()
    app_spec_names_lower = {n.lower() for n in APP_SPEC_NAMES}
    for name, text in texts.items():
        lname = Path(name).name.lower()
        if lname in app_spec_names_lower or "appspec" in lname or "manifest" in lname:
            spec_files.append(name)
            if name.lower().endswith(".json"):
                try:
                    data = json.loads(text)
                except json.JSONDecodeError:
                    data = text
                if isinstance(data, dict):
                    keywords |= tokenize_words(json.dumps(data, ensure_ascii=False))
                elif isinstance(data, str):
                    keywords |= tokenize_words(data)
            else:
                keywords |= tokenize_words(text)
    return sorted(set(spec_files)), keywords


def source_body_text(texts: dict[str, str]) -> str:
    chunks = []
    for name, text in texts.items():
        if Path(name).suffix in SOURCE_SUFFIXES and not any(token in name.lower() for token in ("appspec", "manifest", "acceptance")):
            chunks.append(text.lower())
    return "\n".join(chunks)


def list_tests(root: Path) -> list[str]:
    candidates = []
    for path in root.rglob("*"):
        if not path.is_file() or should_skip(path, root):
            continue
        r = rel(path, root)
        if r.startswith("test/") or "/test/" in r or r.endswith("_test.dart") or r.endswith("_test.py"):
            candidates.append(r)
    return sorted(candidates)[:50]


def list_tests_from_texts(texts: dict[str, str]) -> list[str]:
    """List test files from the same git snapshot being scanned."""
    candidates = []
    for name in texts:
        if name.startswith("test/") or "/test/" in name or name.endswith("_test.dart") or name.endswith("_test.py"):
            candidates.append(name)
    return sorted(candidates)[:50]


def git_ref_exists(repo: Path, ref: str | None) -> bool:
    if not ref:
        return False
    return run_git(repo, ["rev-parse", "--verify", f"{ref}^{{commit}}"] ) is not None


def summarize_human_diff(repo: Path, base_ref: str | None, modified_ref: str | None) -> dict[str, Any] | None:
    if not (git_ref_exists(repo, base_ref) and git_ref_exists(repo, modified_ref)):
        return None
    base_commit = run_git(repo, ["rev-parse", str(base_ref)])
    modified_commit = run_git(repo, ["rev-parse", str(modified_ref)])
    name_status = run_git(repo, ["diff", "--name-status", str(base_ref), str(modified_ref)]) or ""
    stat = run_git(repo, ["diff", "--shortstat", str(base_ref), str(modified_ref)]) or ""
    files = []
    categories: dict[str, int] = {}
    for line in name_status.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            status, file_name = parts[0], parts[-1]
            files.append({"status": status, "path": file_name})
            head = file_name.split("/", 1)[0]
            categories[head] = categories.get(head, 0) + 1
    diff_text = run_git(repo, ["diff", "--unified=0", str(base_ref), str(modified_ref)]) or ""
    lowered = (diff_text or "").lower()
    inferred = []
    if any(f["path"].startswith("lib/") for f in files):
        inferred.append("Generator templates should emit richer domain-specific lib/ UI structure before delivery.")
    if any(f["path"].startswith("test/") or f["path"].endswith("_test.dart") for f in files):
        inferred.append("Generated widget/unit tests should be aligned with the final domain UI, not default template expectations.")
    if any("android" in f["path"] or "ios" in f["path"] for f in files):
        inferred.append("Platform metadata labels/assets should be derived from finalized AppSpec and checked after repair.")
    if "counter" in lowered or "flutter demo" in lowered:
        inferred.append("Add a pre-delivery gate that rejects Flutter counter/demo remnants after human repair.")
    if "prompt" in lowered:
        inferred.append("Add a prompt-leak scanner to generation and packaging gates.")
    return {
        "base_ref": base_ref,
        "modified_ref": modified_ref,
        "base_commit": base_commit,
        "modified_commit": modified_commit,
        "shortstat": stat,
        "changed_files": files[:200],
        "changed_file_count": len(files),
        "top_level_categories": categories,
        "inferred_suggestions": inferred,
    }


def build_report(repo: Path, base_ref: str | None, modified_ref: str | None) -> dict[str, Any]:
    repo = repo.resolve()
    ref_texts = collect_texts_at_ref(repo, base_ref)
    texts = ref_texts or collect_texts(repo)
    scan_ref = base_ref if ref_texts is not None else None
    findings: list[Finding] = []
    rules: list[ReusableRule] = []

    counter_files, counter_evidence = grep_patterns(texts, COUNTER_PATTERNS)
    if counter_files:
        findings.append(Finding(
            "flutter_default_counter_trace", "high",
            "Flutter default counter/demo template traces remain in source.",
            counter_files, counter_evidence,
        ))
        rules.append(ReusableRule(
            "reject_flutter_counter_template", "gate",
            "Fail generated repos when lib/ or tests contain counter/demo strings such as MyHomePage, _counter, or Flutter Demo Home Page.",
            counter_evidence[:5],
        ))

    prompt_files, prompt_evidence = grep_patterns(texts, PROMPT_LEAK_PATTERNS)
    if prompt_files:
        findings.append(Finding(
            "raw_prompt_leak", "high",
            "Raw user/generator prompt text appears to be present in source or metadata.",
            prompt_files, prompt_evidence,
        ))
        rules.append(ReusableRule(
            "scan_prompt_leaks", "gate",
            "Add a packaging/source scanner that blocks raw prompt fields and slash-command text from deliverable source/metadata.",
            prompt_evidence[:5],
        ))

    generic_files, generic_evidence = grep_patterns(texts, GENERIC_UI_PATTERNS)
    if generic_files:
        findings.append(Finding(
            "toy_generic_ui", "medium",
            "Generic/toy UI wording suggests a one-field or placeholder experience.",
            generic_files, generic_evidence,
        ))
        rules.append(ReusableRule(
            "require_domain_ui_copy", "template",
            "Require domain-specific labels, empty states, actions, and at least two meaningful UI sections before delivery.",
            generic_evidence[:5],
        ))

    spec_files, spec_keywords = discover_specs_from_texts(texts)
    body = source_body_text(texts)
    if spec_files and spec_keywords:
        reflected = sorted([kw for kw in spec_keywords if kw.lower() in body])
        missing = sorted(spec_keywords - set(reflected))
        # Only use a bounded, best-effort signal to avoid noisy giant manifests.
        important_missing = [kw for kw in missing if len(kw) >= 4][:20]
        if len(reflected) < max(2, min(6, len(spec_keywords) // 8)) and important_missing:
            findings.append(Finding(
                "appspec_promises_not_reflected", "medium",
                "Best-effort keyword check found AppSpec/manifest concepts that are weakly reflected in code.",
                spec_files, [f"missing_or_weak_keywords={important_missing[:12]}", f"reflected_keywords={reflected[:12]}"]
            ))
            rules.append(ReusableRule(
                "cross_check_appspec_keywords", "gate",
                "Compare AppSpec/manifest domain keywords against lib/ source and screenshot/acceptance evidence; flag weak reflection for repair.",
                spec_files[:5],
            ))

    tests = list_tests_from_texts(texts)
    if not tests:
        findings.append(Finding(
            "missing_tests", "medium",
            "No test files were found in test/ or *_test.* paths.",
            [], [],
        ))
        rules.append(ReusableRule(
            "generate_domain_widget_tests", "test",
            "Always generate at least one widget/unit test asserting domain-specific first-screen text and rejecting default counter UI.",
            [],
        ))

    metadata_files, metadata_evidence = grep_patterns(texts, [r"android:label=\"(?:flutter|sample|untitled|demo)", r"CFBundleDisplayName</key>\s*<string>(?:Flutter|Sample|Untitled|Demo)"])
    if metadata_files:
        findings.append(Finding(
            "stale_metadata_label", "medium",
            "Platform metadata appears to contain stale template labels.",
            metadata_files, metadata_evidence,
        ))
        rules.append(ReusableRule(
            "verify_platform_labels", "gate",
            "Check Android/iOS display labels after manual repair and before package handoff.",
            metadata_evidence[:5],
        ))

    human_diff = summarize_human_diff(repo, base_ref, modified_ref)
    if human_diff and human_diff.get("inferred_suggestions"):
        for i, suggestion in enumerate(human_diff["inferred_suggestions"], 1):
            rules.append(ReusableRule(
                f"human_diff_rule_{i}", "generator",
                suggestion,
                [f"{human_diff['base_ref']}..{human_diff['modified_ref']}", human_diff.get("shortstat", "")],
            ))

    base_commit = run_git(repo, ["rev-parse", str(base_ref or "HEAD")]) if (base_ref or (repo / ".git").exists()) else None
    modified_commit = None
    if modified_ref:
        modified_commit = run_git(repo, ["rev-parse", str(modified_ref)])

    top_reasons = []
    reason_map = {
        "flutter_default_counter_trace": "Generated source still contains Flutter counter/demo template traces.",
        "raw_prompt_leak": "Generated source or metadata leaks raw prompt/generation text.",
        "toy_generic_ui": "Generated UI appears toy/generic rather than domain-specific.",
        "appspec_promises_not_reflected": "AppSpec promises are weakly reflected in Flutter source.",
        "missing_tests": "Generated repo lacks tests proving domain UI behavior.",
        "stale_metadata_label": "Platform metadata labels look stale/template-derived.",
    }
    for finding in findings:
        top_reasons.append(reason_map.get(finding.code, finding.message))

    verdict = "pass" if not findings and not (human_diff and human_diff.get("inferred_suggestions")) else "needs_generator_improvement"
    return {
        "schema_version": 1,
        "source_repo": str(repo),
        "base_commit": base_commit,
        "human_modified_commit": modified_commit,
        "verdict": verdict,
        "top_manual_work_reasons": top_reasons[:10],
        "reusable_rules": [asdict(rule) for rule in rules],
        "findings": [asdict(f) for f in findings],
        "observed": {
            "scanned_ref": scan_ref or "working_tree",
            "text_file_count": len(texts),
            "appspec_or_manifest_files": spec_files,
            "test_files": tests,
        },
        "human_diff": human_diff,
        "non_goals": [
            "No App Store rejection learning.",
            "No enterprise knowledge-base ingestion.",
            "No security manual ingestion.",
            "No automatic active skill mutation.",
        ],
    }


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# /gapp 0-1 Source Repo Learning Report",
        "",
        f"- Source repo: `{report['source_repo']}`",
        f"- Base commit: `{report.get('base_commit') or 'unknown'}`",
        f"- Human modified commit: `{report.get('human_modified_commit') or 'n/a'}`",
        f"- Verdict: **{report['verdict']}**",
        "",
        "## Top manual-work reasons",
    ]
    if report["top_manual_work_reasons"]:
        lines += [f"- {item}" for item in report["top_manual_work_reasons"]]
    else:
        lines.append("- None detected by the current best-effort scanner.")
    lines += ["", "## Reusable rules"]
    if report["reusable_rules"]:
        for rule in report["reusable_rules"]:
            lines.append(f"- **{rule['id']}** (`{rule['target']}`): {rule['recommendation']}")
    else:
        lines.append("- None inferred.")
    lines += ["", "## Findings"]
    if report["findings"]:
        for f in report["findings"]:
            lines.append(f"- **{f['code']}** [{f['severity']}]: {f['message']}")
            for ev in f.get("evidence", [])[:3]:
                lines.append(f"  - `{ev}`")
    else:
        lines.append("- No source-level issues detected.")
    if report.get("human_diff"):
        diff = report["human_diff"]
        lines += [
            "", "## Human diff summary",
            f"- Range: `{diff['base_ref']}..{diff['modified_ref']}`",
            f"- Shortstat: {diff.get('shortstat') or 'n/a'}",
            f"- Changed files: {diff.get('changed_file_count', 0)}",
        ]
        for item in diff.get("inferred_suggestions", []):
            lines.append(f"- Inferred: {item}")
    lines += [
        "", "## Non-goals",
        "- App Store rejection learning",
        "- Enterprise KB ingestion",
        "- Security manual ingestion",
        "- Automatic active skill mutation",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Learn reusable /gapp generator improvements from a produced Flutter/Dart source repo.")
    parser.add_argument("--repo", required=True, help="Path to a /gapp-produced source repo")
    parser.add_argument("--base-ref", help="Optional generated/base git ref")
    parser.add_argument("--modified-ref", help="Optional human-modified git ref/branch/commit")
    parser.add_argument("--out-dir", help="Output directory; defaults to <repo>/repo_learning")
    args = parser.parse_args(argv)

    repo = Path(args.repo).expanduser().resolve()
    if not repo.exists() or not repo.is_dir():
        raise SystemExit(f"repo does not exist or is not a directory: {repo}")
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else repo / "repo_learning"
    out_dir.mkdir(parents=True, exist_ok=True)

    report = build_report(repo, args.base_ref, args.modified_ref)
    json_path = out_dir / "repo_learning_report.json"
    md_path = out_dir / "repo_learning_summary.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(report, md_path)
    print(json.dumps({"report": str(json_path), "summary": str(md_path), "verdict": report["verdict"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
