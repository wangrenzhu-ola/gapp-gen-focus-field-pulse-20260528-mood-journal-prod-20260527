# Story #51 EvidencePack Golden Parity

Parent Epic: <https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/44>  
Story: <https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/51>  
Contract basis: `docs/evidence-pack/issue-294/evidence-pack-contract.json`

This directory records the first concrete EvidencePack golden sample for SG-6.
It does not run legacy `autoByA` code, signing, App Store Connect, MFA, payment,
real purchase, certificates, provisioning profiles, or production distribution.
Those surfaces remain represented as explicit blockers or non-applicable
comparison dimensions.

## Golden Samples

The SG-6 catalog remains:

1. `GS-LIGHT-CONTENT`
2. `GS-UTILITY`
3. `GS-SUBSCRIPTION-IAP`
4. `GS-ASSET-HEAVY`
5. `GS-BOUNDARY-FAILURE`

The required acceptance slice for this Story is `GS-UTILITY`, captured in
`evidence-packs/gs-utility-evidence-pack.json`.

## GS-UTILITY Readback

The sample uses the sanitized PackageProfile utility fixture and current
pipeline contracts to record:

- old/new refs through the legacy `autoByA` baseline and current repository refs
- config/build log evidence through PackageProfile pipeline and release-pack refs
- bundle/version readback from current release-pack closeout
- repo-readable asset manifest evidence from `review-assets/asset_file_manifest.json`
- metadata mapping evidence from PackageProfile runtime
- failure recovery evidence through typed sensitive-field redaction/blockers
- manual minutes as human-only windows, excluding machine runtime

## Validate

```bash
python3 docs/evidence-pack/issue-51/validate.py
```
