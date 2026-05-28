---
title: Real Asset File Manifest for Review Assets
date: 2026-05-21
category: integration-issues
module: flutter-review-assets
problem_type: integration_issue
component: tooling
symptoms:
  - Review assets could look ready while only Markdown briefs/specs existed.
  - Missing runtime screenshots, icon PNG, or launch PNG were not represented as blocking file-evidence failures.
  - A corrupt PNG could produce null dimensions without blocking manifest readiness.
root_cause: missing_validation
resolution_type: code_fix
severity: high
tags: [review-assets, asset-manifest, screenshots, gcw, issue-47]
---

# Real Asset File Manifest for Review Assets

## Problem
Issue #47 required `flutter-review-assets` to prove real image assets through `asset_file_manifest.json`. The previous flow could treat prompt/spec Markdown and screenshot briefs as reviewable assets, which let missing or unreadable real screenshots slip through the acceptance surface.

## Symptoms
- `review_assets` could be generated without a real `asset_file_manifest.json` describing image files.
- Missing icon, launch image, or 4-6 runtime/store screenshots did not force a blocked verdict.
- Per-image fields such as `path`, `sha256`, `size`, `dimensions`, `source`, and `role` were not enforced across the acceptance path.
- Review found that unreadable/corrupt image dimensions could still leave the manifest marked ready.

## What Didn't Work
- Treating `icon_spec.md`, `launch_image_spec.md`, and screenshot scene Markdown as delivery evidence did not satisfy the story requirement because prompts and briefs are not image assets.
- Artifact-only smoke fixtures verified the file contract, but they did not replace live emulator/device screenshot capture. Full black-box acceptance still requires fresh runtime/store screenshots.

## Solution
`skills/flutter-review-assets/generate_assets.py` now builds a real image manifest from supplied runtime screenshots, a provided launch image, and generated Flutter project launcher icons. Each manifest entry includes hash, size, dimensions, source, and role.

The manifest is blocked unless it has:
- at least one real icon image
- one real launch image
- 4-6 runtime/store screenshot images
- readable width and height for every listed image

The smoke test `tests/test_smoke_review_assets.sh` covers the passing file-evidence path and a corrupt PNG regression path where unreadable dimensions must block readiness.

## Why This Works
The acceptance contract now depends on real file metadata instead of narrative assets. A pack cannot become ready unless the machine-readable manifest proves the image files exist and are readable, and the compliance checks consume that manifest before marking screenshot and review-deception gates clear.

## Prevention
- Keep prompt/spec Markdown advisory only; do not count it as image evidence.
- Add regression coverage whenever a new required manifest field is introduced.
- Preserve the runtime/device screenshot gap in phase handoffs until an emulator or device capture phase actually runs.

## Related Issues
- https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/47
- `reports/gh:debug.md`
- `reports/gh:review.md`
- `reports/gh:debug-review-r1.md`
