# Flutter Production Metrics

Story #157 owns the first production-efficiency contract for Epic #155.

## Contract

`production_manifest.schema.json` defines the machine-readable manifest emitted by production baseline runs. It is intentionally platform-aware:

- `platforms.android` records APK/build/acceptance evidence.
- `platforms.ios` records Flutter iOS/Xcode/CocoaPods/simulator/signing readiness and blockers.
- `metrics.platform_blockers` and `metrics.failure_reason_taxonomy` separate Android failures from iOS failures.
- `historical_baseline` maps Epic #132 Android evidence as historical-only and includes an explicit iOS gap row.

## Baseline runner

Dry-run contract/probe mode:

```bash
python3 skills/flutter-production-metrics/baseline_runner.py \
  "A simple daily focus timer app" \
  --output-dir test_output/story_157_production_baseline \
  --json
```

Executable Android baseline mode (requires Flutter):

```bash
python3 skills/flutter-production-metrics/baseline_runner.py \
  "A simple daily focus timer app" \
  --output-dir test_output/story_157_production_baseline \
  --execute \
  --json
```

The iOS lane currently records readiness/probe evidence and precise blockers. Later Epic #155 iOS-lane work should replace readiness-only rows with simulator build/install/launch artifacts while preserving the same manifest fields.

## Story #173 batch queue

Default dry-run classification mode queues 10 low-risk tool ideas, writes one durable namespace per job, and emits `batch-summary.json` + `batch-report.md` with throughput metrics and explainable failure taxonomy:

```bash
python3 skills/flutter-production-metrics/batch_runner.py \
  --output-dir test_output/story_173_batch_queue \
  --jobs 3 \
  --json
```

Legacy `/gapp` alias:

```bash
bin/gapp batch --output-dir test_output/story_173_batch_queue --jobs 3 --json
```

Executable mode calls `gapp generate` for each queued idea and preserves each successful job's manifest, APK, screenshots, acceptance report, logs, and `job-record.json`. Failed jobs are not counted as delivered; they carry an explainable `failure_classification` instead:

```bash
bin/gapp batch --execute --acceptance --dry-run-acceptance --jobs 2 --json
```
