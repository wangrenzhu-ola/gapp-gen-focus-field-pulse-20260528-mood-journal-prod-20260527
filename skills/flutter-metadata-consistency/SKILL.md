# flutter-metadata-consistency

Validate that generated store metadata, screenshot plans, privacy copy, and permission copy stay consistent with the AppSpec and runtime acceptance evidence.

## Contract

Input:

- Compiled AppSpec YAML or JSON.
- Review-assets output directory from `flutter-review-assets`.
- Black-box acceptance output directory from `flutter-blackbox-acceptance`.
- Output directory for this gate.

Output:

- `metadata_consistency_report.json`

The gate fails closed. Missing, unreadable, stale, or unlinked runtime evidence produces `overall_verdict: BLOCK`. Review asset text is treated as claims to validate, not as runtime proof.

## Usage

```bash
python3 skills/flutter-metadata-consistency/check.py \
  --appspec appspec.yaml \
  --review-assets-dir review-assets \
  --acceptance-dir acceptance-output \
  --output-dir metadata-consistency-output
```

## Acceptance

- The report links each finding to concrete source and output artifact paths.
- BLOCK findings include remediation text naming the artifact to fix.
- `acceptance_result.json` must exist and have `verdict: PASS` before this gate can pass.
- A screenshot or runtime readback artifact must exist and be linked from a finding before this gate can pass.
