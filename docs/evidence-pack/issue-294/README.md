# Issue #294 EvidencePack Contract

Demand-pool epic: <https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/294>  
Parent Feature: <https://github.com/wangrenzhu-ola/ai-infra-demand-pool/issues/296>

This directory defines the contract for old-tool parity evidence: golden sample categories, evidence schema, comparison dimensions, and manual intervention minute recording.

## Files

- `evidence-pack-contract.json` — machine-readable golden sample and EvidencePack contract.
- `validate.py` — local no-dependency validator.

## Golden sample categories

The initial category catalog is:

1. `GS-LIGHT-CONTENT` — basic content/metadata package.
2. `GS-UTILITY` — utility/tool package with deterministic scaffold/config expectations.
3. `GS-SUBSCRIPTION-IAP` — subscription/IAP package, with paid/account/ASC/payment checks represented as blockers.
4. `GS-ASSET-HEAVY` — icon, launch image, screenshot, and material-pack-heavy package.
5. `GS-BOUNDARY-FAILURE` — expected failure/blocker package proving the pipeline does not fabricate success.

## Evidence dimensions

EvidencePack comparison must cover source commit/profile refs, build or config logs, bundle/version, icon/launch, StoreKit/IAP, metadata/listing, failure recovery, and manual intervention minutes.

## Manual minute rule

`manual <= 30min` means the sum of human-only intervention windows. It does **not** include machine build time, queue wait time, simulator/device startup, automated validation, screenshot collection, downloads, or cache time.

## Safety boundary

This artifact does not produce real packages and does not touch signing, certificates, provisioning profiles, ASC, MFA, payment, real accounts, or production app distribution. Those surfaces remain explicit blockers unless separately owner-authorized.

## Validate

```bash
python3 docs/evidence-pack/issue-294/validate.py
```
