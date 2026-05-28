# Issue #297 Story Artifact

This directory is the concrete repository output for `wangrenzhu-ola/ai-infra-demand-pool#297`.

## Files

- `package-profile-field-matrix.md` — human-readable mapping matrix.
- `package-profile-field-matrix.json` — machine-readable artifact future #291/#296 implementation can parse.
- `validate.py` — no-dependency validator for coverage, classification enums, and evidence anchors.

## What this closes

#297 is scoped as a Story-level fact source, not PackageProfile runtime implementation. The output makes the old autoByA Feishu/Bitable and batch queue facts visible in GitHub, versioned, reviewable, and parseable.

## Sensitive boundary

This artifact intentionally records credential-bearing inputs such as cookie/CSRF as `blocked`. It does not request or validate credentials, does not access production Feishu/Bitable, and does not start package generation.

## Validate

```bash
python3 docs/story-artifacts/issue-297/validate.py
```
