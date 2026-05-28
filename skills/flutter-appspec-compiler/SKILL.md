---
name: flutter-appspec-compiler
description: Compile one-sentence A-package product intent into a deterministic Flutter AppSpec contract.
---

# Flutter AppSpec Compiler

## Trigger
Use for phase P1 of 巨风灵光: natural language app idea → structured AppSpec.

## Inputs
- One-sentence product intent.
- Optional: target market, category, users, monetization, style, reference apps, compliance constraints.

## Outputs
- `appspec.yaml` or `appspec.json`.
- Missing-field report.
- Acceptance checklist for downstream runtime/assets/build/black-box phases.

## Required AppSpec Fields
- app identity: display name, package/bundle hint, category.
- selected template and MVP scenario.
- pages and user flows.
- data model and persistence needs.
- permissions and privacy notes.
- asset requirements: icon, launch image, screenshot count, store copy.
- build/acceptance requirements.

## Gate
Do not start Flutter generation unless AppSpec passes schema validation or records a clear blocker.
