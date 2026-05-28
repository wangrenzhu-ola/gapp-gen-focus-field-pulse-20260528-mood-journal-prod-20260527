# Safety Preflight Report

**Risk Level:** high
**Gate Decision:** block
**Manual Review Required:** True

## Risk Categories

- ugc_content_safety

## Matched KB References

- **App Store content-moderation-api** (`ent-biz-5DAA`)
  Source: https://github.com/wangrenzhu-ola/ai-infra-enterprise-kb/blob/main/docs/business-domains/apple-review-countermeasure/20260507-app-store-content-moderation-api-5daa0045.md
- **App Store ugc-safety-features** (`ent-biz-BE37`)
  Source: https://github.com/wangrenzhu-ola/ai-infra-enterprise-kb/blob/main/docs/business-domains/apple-review-countermeasure/20260507-app-store-ugc-safety-features-be374e9c.md

## Required Checks

- [ ] content-moderation-active
- [ ] ugc-filter-report-block-present

## Store Metadata Guidance

Add disclosure and compliance notes for 'App Store content-moderation-api'; required check: content-moderation-active; Add disclosure and compliance notes for 'App Store ugc-safety-features'; required check: ugc-filter-report-block-present

## Blockers (Generation Blocked)

- [ent-biz-5DAA] App Store content-moderation-api: requires manual review (content-moderation-active)
- [ent-biz-BE37] App Store ugc-safety-features: requires manual review (ugc-filter-report-block-present)
