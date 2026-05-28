# Issue #293 LearningLoop Contract

Demand-pool epic: <https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/293>  
Parent Feature: <https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/296>

This directory defines the contract for turning A-package colleagues' manual package diffs into learning artifacts without contaminating the production PackagePipeline.

## Files

- `learning-loop-contract.json` — machine-readable Case Card / Rule Card / golden replay contract.
- `validate.py` — local no-dependency validator.

## Core model

1. **Case Card** captures one manual diff as a redacted, reviewable learning case: source pointer, diff summary, business intent, observed problem, expected behavior, sensitive review, and replay refs.
2. **Rule Card** generalizes one or more Case Cards into a candidate rule: trigger conditions, action plan, non-goals, counterexamples, replay requirements, promotion gates, status, and version.
3. **Golden Replay** validates a Rule Card against EvidencePack samples: expected vs observed dimensions, blockers, and manual intervention windows.

## Production contamination guard

Manual diffs do **not** flow directly into production. The lifecycle is:

```text
manual diff -> Case Card -> redaction/triage -> draft/quarantined Rule Card
  -> counterexamples + golden replay -> owner approval -> versioned opt-in only
```

Production PackagePipeline must ignore draft/quarantined rules. A future pipeline may use only an approved, versioned rule explicitly selected by config or release contract.

## Safety boundary

This artifact does not read private repos, ingest private source code, run legacy autoByA code, touch real accounts, or modify production package behavior. Sensitive surfaces such as signing, certificates, provisioning profiles, ASC, MFA, and payment remain blockers.

## Validate

```bash
python3 docs/learning-loop/issue-293/validate.py
```
