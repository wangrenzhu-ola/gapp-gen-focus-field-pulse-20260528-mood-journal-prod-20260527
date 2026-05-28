#!/usr/bin/env python3
"""Source repository publishing helpers for 巨风灵光 (/gapp).

This module stages a generated Flutter project as a clean, human-cloneable
source repository, optionally creates/updates a private GitHub repository via
`gh`, and returns machine-readable evidence for `gapp_manifest.json`.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any


DEFAULT_OWNER = "wangrenzhu-ola"
DEFAULT_PREFIX = "jufeng-lingguang"
DEFAULT_BRANCH = "main"
DEFAULT_HUMAN_OWNER = "吴子荣"
DEFAULT_DEMAND_ISSUE = "https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/193"
DEFAULT_GOAL_ISSUE = "https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/181"

EXCLUDED_DIR_NAMES = {
    ".git",
    ".dart_tool",
    ".gradle",
    ".pub-cache",
    ".idea",
    ".vscode",
    "build",
    "DerivedData",
    "Pods",
    "intermediates",
}

EXCLUDED_FILE_NAMES = {
    ".env",
    ".env.local",
    ".flutter-plugins",
    ".flutter-plugins-dependencies",
    "key.properties",
    "local.properties",
    "debug.keystore",
    "upload-keystore.jks",
}

EXCLUDED_SUFFIXES = (
    ".keystore",
    ".jks",
    ".p12",
    ".mobileprovision",
    ".xcarchive",
)

MANAGED_GITIGNORE_BLOCK = """

# --- managed by 巨风灵光 source-repo publisher ---
.dart_tool/
.flutter-plugins
.flutter-plugins-dependencies
.gradle/
build/
android/.gradle/
android/app/build/
ios/Pods/
ios/.symlinks/
ios/Flutter/ephemeral/
DerivedData/
*.xcarchive
*.iml
*.log
.env
.env.*
local.properties
key.properties
*.keystore
*.jks
*.p12
*.mobileprovision
# Generated APKs/material packages are tracked from the delivery pack or release,
# not as source repository build outputs.
*.apk
*.aab
""".strip()


@dataclasses.dataclass(frozen=True)
class SourceRepoConfig:
    owner: str = DEFAULT_OWNER
    prefix: str = DEFAULT_PREFIX
    repo_name: str | None = None
    private: bool = True
    branch: str = DEFAULT_BRANCH
    run_id: str = ""
    slug: str = ""
    app_display_name: str = ""
    human_acceptance_owner: str = DEFAULT_HUMAN_OWNER
    demand_issue_url: str = DEFAULT_DEMAND_ISSUE
    goal_issue_url: str = DEFAULT_GOAL_ISSUE
    gh_cli: str = "gh"
    publish: bool = False
    verify_clone: bool = False
    verify_flutter_analyze: bool = False


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def slugify_repo_part(value: str, *, limit: int = 64) -> str:
    cleaned = re.sub(r"[^a-z0-9-]+", "-", value.lower()).strip("-")
    cleaned = re.sub(r"-+", "-", cleaned)
    return (cleaned or "app")[:limit].strip("-") or "app"


def default_run_id(slug: str) -> str:
    return f"{slugify_repo_part(slug, limit=32)}-{time.strftime('%Y%m%d%H%M%S', time.gmtime())}"


def build_repo_name(config: SourceRepoConfig) -> str:
    if config.repo_name:
        return slugify_repo_part(config.repo_name, limit=96)
    run_part = slugify_repo_part(config.run_id or default_run_id(config.slug), limit=32)
    date_part = time.strftime("%Y%m%d", time.gmtime())
    slug_part = slugify_repo_part(config.slug or config.app_display_name or "app", limit=36)
    return slugify_repo_part(f"{config.prefix}-{slug_part}-{date_part}-{run_part}", limit=96)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _should_skip(path: Path) -> bool:
    name = path.name
    if name in EXCLUDED_DIR_NAMES or name in EXCLUDED_FILE_NAMES:
        return True
    if name.endswith(EXCLUDED_SUFFIXES):
        return True
    return False


def copy_tree_filtered(src: Path, dst: Path, *, skipped: list[str]) -> None:
    src = src.resolve()
    dst.mkdir(parents=True, exist_ok=True)
    for child in src.iterdir():
        rel = child.relative_to(src).as_posix()
        if _should_skip(child):
            skipped.append(rel)
            continue
        target = dst / child.name
        if child.is_dir():
            copy_tree_filtered(child, target, skipped=skipped)
            if not any(target.iterdir()):
                target.rmdir()
        elif child.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(child, target)


def copy_optional(src: Path | None, dst: Path, *, skipped: list[str]) -> bool:
    if not src:
        return False
    src = Path(src)
    if not src.exists():
        return False
    if _should_skip(src):
        skipped.append(src.name)
        return False
    if src.is_dir():
        if dst.exists():
            shutil.rmtree(dst)
        copy_tree_filtered(src, dst, skipped=skipped)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return True


def ensure_gitignore(staging_dir: Path) -> None:
    path = staging_dir / ".gitignore"
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if "managed by 巨风灵光 source-repo publisher" not in existing:
        existing = existing.rstrip() + "\n" + MANAGED_GITIGNORE_BLOCK + "\n"
    path.write_text(existing, encoding="utf-8")


def write_readme(staging_dir: Path, *, config: SourceRepoConfig, manifest: dict[str, Any], repo_name: str) -> None:
    run_id = config.run_id or manifest.get("run_id") or default_run_id(config.slug)
    app_name = config.app_display_name or manifest.get("app_display_name") or manifest.get("slug") or config.slug
    lines = [
        f"# {app_name}",
        "",
        "This private repository was created automatically by 巨风灵光 (`/gapp`) so a human reviewer can clone, inspect, and optimize the generated A-package source.",
        "",
        "## Traceability",
        "",
        f"- Run ID: `{run_id}`",
        f"- Slug: `{config.slug or manifest.get('slug')}`",
        f"- Generated at: `{utc_now()}`",
        f"- Human acceptance owner: `{config.human_acceptance_owner}`",
        f"- Demand Story: {config.demand_issue_url}",
        f"- Parent Goal: {config.goal_issue_url}",
        f"- Intended GitHub repo: `{config.owner}/{repo_name}`",
        "",
        "## Build / test",
        "",
        "```bash",
        "flutter pub get",
        "flutter analyze",
        "flutter test",
        "flutter build apk --release --target-platform android-arm64",
        "```",
        "",
        "## Human optimization flow",
        "",
        "1. Clone this repository.",
        "2. Create a branch for manual optimization or review fixes.",
        "3. Commit changes with focused messages and open a PR.",
        "4. Link the PR back to the demand Story and generated run ID.",
        "5. Feed accepted diffs into the A-package diff-learning workflow.",
        "",
        "## Included governance artifacts",
        "",
        "- `gapp_artifacts/appspec.yaml` — source AppSpec.",
        "- `gapp_artifacts/gapp_manifest.json` — production manifest snapshot.",
        "- `gapp_artifacts/review_assets/` — review/metadata/material artifacts.",
        "- `gapp_artifacts/product_report.md` and `product_readiness_report.md` when available.",
        "",
        "## Excluded by design",
        "",
        "Build caches, local machine configuration, signing material, generated APK/AAB binaries, Gradle intermediates, Flutter `.dart_tool`, and platform-side restricted configuration are intentionally excluded from source control.",
        "",
    ]
    (staging_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")


def collect_source_audit(staging_dir: Path) -> dict[str, Any]:
    file_count = 0
    total_bytes = 0
    suspicious_paths: list[str] = []
    required = ["README.md", ".gitignore", "pubspec.yaml", "lib/main.dart", "gapp_artifacts/appspec.yaml", "gapp_artifacts/gapp_manifest.json"]
    missing_required = [p for p in required if not (staging_dir / p).exists()]
    for path in staging_dir.rglob("*"):
        rel_path = path.relative_to(staging_dir)
        if any(part in EXCLUDED_DIR_NAMES for part in rel_path.parts):
            continue
        if not path.is_file():
            continue
        file_count += 1
        total_bytes += path.stat().st_size
        rel = rel_path.as_posix()
        if any(part in EXCLUDED_DIR_NAMES for part in path.relative_to(staging_dir).parts):
            suspicious_paths.append(rel)
        if path.name in EXCLUDED_FILE_NAMES or path.name.endswith(EXCLUDED_SUFFIXES):
            suspicious_paths.append(rel)
    return {
        "file_count": file_count,
        "total_bytes": total_bytes,
        "missing_required": missing_required,
        "suspicious_paths": sorted(set(suspicious_paths)),
        "verdict": "pass" if not missing_required and not suspicious_paths else "fail",
    }


def stage_source_repo(
    *,
    staging_dir: Path,
    project_dir: Path,
    output_root: Path,
    paths: dict[str, Path],
    manifest: dict[str, Any],
    config: SourceRepoConfig,
) -> dict[str, Any]:
    repo_name = build_repo_name(config)
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    skipped: list[str] = []
    copy_tree_filtered(project_dir, staging_dir, skipped=skipped)
    artifacts = staging_dir / "gapp_artifacts"
    copy_optional(paths.get("appspec"), artifacts / "appspec.yaml", skipped=skipped)
    copy_optional(paths.get("manifest"), artifacts / "gapp_manifest.json", skipped=skipped)
    copy_optional(paths.get("review_assets"), artifacts / "review_assets", skipped=skipped)
    copy_optional(paths.get("acceptance"), artifacts / "acceptance", skipped=skipped)
    for key, filename in [
        ("product_report_md", "product_report.md"),
        ("product_report_json", "product_report.json"),
        ("product_readiness_report_md", "product_readiness_report.md"),
        ("product_readiness_report_json", "product_readiness_report.json"),
        ("qa_report", "qa_report.md"),
        ("compliance_report", "compliance_report.md"),
        ("acceptance_report", "acceptance_report.md"),
    ]:
        copy_optional(paths.get(key), artifacts / filename, skipped=skipped)
    ensure_gitignore(staging_dir)
    write_readme(staging_dir, config=config, manifest=manifest, repo_name=repo_name)
    source_manifest = {
        "schema_version": "gapp-source-repo-manifest.v1",
        "repo_name": repo_name,
        "owner": config.owner,
        "run_id": config.run_id or manifest.get("run_id"),
        "slug": config.slug or manifest.get("slug"),
        "human_acceptance_owner": config.human_acceptance_owner,
        "demand_issue_url": config.demand_issue_url,
        "goal_issue_url": config.goal_issue_url,
        "staged_at": utc_now(),
        "source_project_dir": str(project_dir),
        "source_output_root": str(output_root),
        "skipped_paths": sorted(set(skipped)),
    }
    (staging_dir / "SOURCE_REPO_MANIFEST.json").write_text(json.dumps(source_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    audit = collect_source_audit(staging_dir)
    return {
        "repo_name": repo_name,
        "staging_path": str(staging_dir),
        "source_manifest_path": str(staging_dir / "SOURCE_REPO_MANIFEST.json"),
        "audit": audit,
        "skipped_paths": sorted(set(skipped)),
    }


def run_cmd(cmd: list[str], *, cwd: Path, timeout: int = 300, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(cmd)}\nstdout={result.stdout[-2000:]}\nstderr={result.stderr[-2000:]}")
    return result


def git_commit_staged_repo(staging_dir: Path, *, message: str) -> str:
    run_cmd(["git", "init", "-b", DEFAULT_BRANCH], cwd=staging_dir)
    run_cmd(["git", "add", "-A"], cwd=staging_dir)
    status = run_cmd(["git", "status", "--short"], cwd=staging_dir).stdout.strip()
    if not status:
        raise RuntimeError("source repo staging produced no git changes")
    run_cmd(
        [
            "git",
            "-c",
            "user.name=Jufeng Lingguang Bot",
            "-c",
            "user.email=lingguang-bot@users.noreply.github.com",
            "commit",
            "-m",
            message,
        ],
        cwd=staging_dir,
    )
    return run_cmd(["git", "rev-parse", "HEAD"], cwd=staging_dir).stdout.strip()


def gh_repo_view(config: SourceRepoConfig, repo_name: str) -> dict[str, Any] | None:
    result = subprocess.run(
        [config.gh_cli, "repo", "view", f"{config.owner}/{repo_name}", "--json", "url,sshUrl,nameWithOwner,defaultBranchRef,isPrivate"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        return None
    return json.loads(result.stdout)


def gh_repo_create(config: SourceRepoConfig, repo_name: str) -> dict[str, Any]:
    cmd = [
        config.gh_cli,
        "repo",
        "create",
        f"{config.owner}/{repo_name}",
        "--description",
        f"巨风灵光 generated source repo for run {config.run_id}",
        "--confirm",
    ]
    cmd.append("--private" if config.private else "--public")
    result = run_cmd(cmd, cwd=Path.cwd(), timeout=120)
    viewed = gh_repo_view(config, repo_name)
    if viewed:
        viewed["create_stdout"] = result.stdout.strip()
        return viewed
    raise RuntimeError(f"GitHub repo create appeared to succeed but repo view failed: {config.owner}/{repo_name}")


def push_staged_repo(staging_dir: Path, *, config: SourceRepoConfig, repo_name: str) -> dict[str, Any]:
    viewed = gh_repo_view(config, repo_name)
    created = False
    if viewed is None:
        viewed = gh_repo_create(config, repo_name)
        created = True
    ssh_url = viewed.get("sshUrl") or f"git@github.com:{config.owner}/{repo_name}.git"
    url = viewed.get("url") or f"https://github.com/{config.owner}/{repo_name}"
    run_cmd(["git", "remote", "remove", "origin"], cwd=staging_dir, check=False)
    run_cmd(["git", "remote", "add", "origin", ssh_url], cwd=staging_dir)
    push = run_cmd(["git", "push", "-u", "origin", f"HEAD:{config.branch}"], cwd=staging_dir, timeout=300, check=False)
    if push.returncode != 0:
        # If an existing repo already has history, preserve it by cloning and committing a normal update.
        with tempfile.TemporaryDirectory(prefix="gapp-source-repo-update-") as tmp:
            update_dir = Path(tmp) / repo_name
            run_cmd(["git", "clone", ssh_url, str(update_dir)], cwd=Path(tmp), timeout=300)
            for child in list(update_dir.iterdir()):
                if child.name == ".git":
                    continue
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            copy_tree_filtered(staging_dir, update_dir, skipped=[])
            run_cmd(["git", "add", "-A"], cwd=update_dir)
            status = run_cmd(["git", "status", "--short"], cwd=update_dir).stdout.strip()
            if status:
                run_cmd(
                    [
                        "git",
                        "-c",
                        "user.name=Jufeng Lingguang Bot",
                        "-c",
                        "user.email=lingguang-bot@users.noreply.github.com",
                        "commit",
                        "-m",
                        f"Update generated source for {config.run_id}",
                    ],
                    cwd=update_dir,
                )
                run_cmd(["git", "push", "origin", f"HEAD:{config.branch}"], cwd=update_dir, timeout=300)
            commit_sha = run_cmd(["git", "rev-parse", "HEAD"], cwd=update_dir).stdout.strip()
            return {"url": url, "ssh_url": ssh_url, "created": created, "commit_sha": commit_sha, "branch": config.branch}
    commit_sha = run_cmd(["git", "rev-parse", "HEAD"], cwd=staging_dir).stdout.strip()
    return {"url": url, "ssh_url": ssh_url, "created": created, "commit_sha": commit_sha, "branch": config.branch}


def clone_readback(*, repo_url: str, staging_dir: Path, config: SourceRepoConfig, repo_name: str) -> dict[str, Any]:
    readback_dir = staging_dir.parent / "source_repo_readback"
    if readback_dir.exists():
        shutil.rmtree(readback_dir)
    result: dict[str, Any] = {"path": str(readback_dir), "verdict": "not_run"}
    clone = run_cmd(["git", "clone", "--depth", "1", repo_url, str(readback_dir)], cwd=staging_dir.parent, timeout=300, check=False)
    result["clone_exit_code"] = clone.returncode
    result["clone_stderr_tail"] = clone.stderr[-1000:]
    if clone.returncode != 0:
        result["verdict"] = "fail"
        return result
    audit = collect_source_audit(readback_dir)
    result["audit"] = audit
    result["head"] = run_cmd(["git", "rev-parse", "HEAD"], cwd=readback_dir).stdout.strip()
    if config.verify_flutter_analyze:
        analyze = run_cmd(["flutter", "analyze"], cwd=readback_dir, timeout=300, check=False)
        result["flutter_analyze"] = {
            "exit_code": analyze.returncode,
            "stdout_tail": analyze.stdout[-2000:],
            "stderr_tail": analyze.stderr[-2000:],
        }
    result["verdict"] = "pass" if audit.get("verdict") == "pass" and (not config.verify_flutter_analyze or result.get("flutter_analyze", {}).get("exit_code") == 0) else "fail"
    return result


def publish_source_repo(
    *,
    project_dir: Path,
    output_root: Path,
    paths: dict[str, Path],
    manifest: dict[str, Any],
    config: SourceRepoConfig,
) -> dict[str, Any]:
    staging_dir = output_root / "source_repo_staging"
    staged = stage_source_repo(
        staging_dir=staging_dir,
        project_dir=project_dir,
        output_root=output_root,
        paths=paths,
        manifest=manifest,
        config=config,
    )
    repo_name = staged["repo_name"]
    evidence: dict[str, Any] = {
        "schema_version": "gapp-source-repo.v1",
        "status": "staged",
        "owner": config.owner,
        "repo_name": repo_name,
        "private": config.private,
        "run_id": config.run_id or manifest.get("run_id"),
        "human_acceptance_owner": config.human_acceptance_owner,
        "demand_issue_url": config.demand_issue_url,
        "goal_issue_url": config.goal_issue_url,
        "staging_path": staged["staging_path"],
        "source_manifest_path": staged["source_manifest_path"],
        "audit": staged["audit"],
        "skipped_paths": staged["skipped_paths"],
        "created_at": utc_now(),
    }
    commit_sha = git_commit_staged_repo(staging_dir, message=f"Add generated source for {config.run_id or manifest.get('run_id')}")
    evidence["local_commit_sha"] = commit_sha
    if not config.publish:
        evidence["status"] = "staged_only"
        return evidence
    pushed = push_staged_repo(staging_dir, config=config, repo_name=repo_name)
    evidence.update(pushed)
    evidence["name_with_owner"] = f"{config.owner}/{repo_name}"
    evidence["clone_command"] = f"git clone {pushed['ssh_url']}"
    evidence["status"] = "published"
    if config.verify_clone:
        evidence["readback"] = clone_readback(repo_url=pushed["ssh_url"], staging_dir=staging_dir, config=config, repo_name=repo_name)
        if evidence["readback"].get("verdict") != "pass":
            evidence["status"] = "published_readback_failed"
    return evidence
