# Issue #297 PackageProfile Field Matrix

This is the durable repository artifact for [ai-infra-demand-pool#297](https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/297).

> Scope: story-level facts for future PackageProfile implementation. This artifact does **not** access production Feishu/Bitable, does **not** store credentials, and does **not** implement the PackageProfile runtime.

## Evidence Sources

- Parent Epic: https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/290
- Parent Feature: https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/296
- Story: https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/297
- Local GCW source run: `~/.hermes/runs/gcw/gcw-ai-infra-demand-pool-issue-290/`
- Local GCW closeout run: `~/.hermes/runs/gcw/gcw-ai-infra-demand-pool-issue-297/`

## Matrix

| ID | Source area | Source fact | PackageProfile target | Classification | Evidence anchors | Sensitive boundary |
|---|---|---|---|---|---|---|
| `feishu-source-url` | Feishu/Bitable | Feishu base/wiki URL identifies the source table or wiki base. | `sourceLocator.feishuUrl` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:29` | URL may identify a private workspace; public evidence must redact workspace-specific parts. |
| `feishu-auth-material` | Feishu/Bitable | Cookie and CSRF token were old-tool inputs. | _none_ | `blocked` | `gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:29`<br>`gcw-ai-infra-demand-pool-issue-290/reports/work.md:46` | Do not store, echo, validate, request, or test cookies, CSRF tokens, MFA, or real account state. |
| `bitable-object-ids` | Feishu/Bitable | App/table/view ids identify the Bitable object. | `sourceLocator.bitableIds.appToken`, `sourceLocator.bitableIds.tableId`, `sourceLocator.bitableIds.viewId` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:29` | Treat ids as potentially workspace-identifying; redact public summaries. |
| `source-artifacts` | Feishu/Bitable | Exported XLSX bytes, metadata, image list, and image-cell map are old-tool outputs. | `sourceArtifacts.xlsx`, `sourceArtifacts.images`, `sourceArtifacts.imageCellMap` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:29`<br>`gcw-ai-infra-demand-pool-issue-290/reports/work.md:29` | Persist only sanitized artifact metadata unless retention is explicitly allowed. |
| `direct-product-fields` | Input fields | Project name, theme, description, logo, launch image, privacy policy, user agreement, and product code are auto-detected from source rows. | `name`, `theme`, `description`, `assets.logo`, `assets.launchImage`, `links.privacyPolicy`, `links.userAgreement`, `iap.productCode` | `reuse/direct` | `gcw-ai-infra-demand-pool-issue-290/reports/work.md:30` | Field values may be private product data; keep evidence scoped to the run. |
| `dart-package-name` | Input fields | Dart package name is sanitized from row/project identity. | `packageIdentity.dartPackageName` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/work.md:30` | Avoid leaking raw private names in shared logs. |
| `additional-fields` | Input fields | additionalFields exist but are TODO/log-level only in old evidence. | `additionalFields` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/work.md:43`<br>`gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:40` | Extra fields may contain sensitive product/business data; redact public excerpts. |
| `batch-queue-state` | Batch queue | Pending/active/completed queues and max concurrency 6 model batch lifecycle. | `batchJob.queueState`, `batchJob.concurrencyLimit` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:30`<br>`gcw-ai-infra-demand-pool-issue-290/reports/work.md:31` | Queue entries must not include raw credentials or private account state. |
| `operator-surfaces` | Manual steps | Source row/config selection, image/template mapping, local Flutter/Xcode readiness, and rename/close lifecycle are manual/operator surfaces. | `operatorInputs`, `assetMappings`, `environmentRequirements` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:30`<br>`gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:31`<br>`gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:33` | Operator inputs must exclude login, cookie, MFA, real account, certificates, and paid account checks. |
| `failure-recovery` | Failure recovery | HTML login redirects, API/image failures, Flutter timeout, rename timeout, and in-memory queue loss are known failure modes. | `evidence.failures`, `evidence.recoveryActions`, `batchJob.resumeState` | `adapter_required` | `gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:29`<br>`gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:30`<br>`gcw-ai-infra-demand-pool-issue-290/reports/gh:plan.md:31`<br>`gcw-ai-infra-demand-pool-issue-290/reports/work.md:47` | Auth failures are recorded as blockers without credential details. |

## Coverage Check

| Required topic | Row IDs | Verdict |
|---|---|---|
| Feishu/Bitable | `feishu-source-url`, `feishu-auth-material`, `bitable-object-ids`, `source-artifacts` | PASS |
| Batch queue | `batch-queue-state` | PASS |
| Input fields | `direct-product-fields`, `dart-package-name`, `additional-fields` | PASS |
| Manual steps | `operator-surfaces` | PASS |
| Failure recovery | `failure-recovery` | PASS |

## Implementation Boundary

- `reuse/direct`: safe candidate PackageProfile fields after typed validation.
- `adapter_required`: requires a credential-safe adapter, deterministic validation, redaction, and evidence readback before implementation.
- `blocked`: must not become a PackageProfile input; record as a blocker and require a safer integration path.

## AC Mapping

- AC-001: covered by rows across Feishu/Bitable, batch queue, input fields, manual steps, and failure recovery.
- AC-002: each row has `reuse/direct`, `adapter_required`, or `blocked` plus evidence anchors.
- AC-003: auth material is explicitly `blocked`; this artifact does not touch login/cookie/MFA/real Feishu/Bitable accounts.
- AC-004: backlink should be posted on #290/#297 after PR creation/merge.
