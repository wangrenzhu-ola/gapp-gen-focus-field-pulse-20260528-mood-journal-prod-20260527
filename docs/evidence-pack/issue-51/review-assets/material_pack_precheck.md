# Material Pack Precheck

| item | required | status | evidence_ref | notes | blockers |
| --- | --- | --- | --- | --- | --- |
| asset_file_manifest | True | present | asset_file_manifest.json | Real image file manifest with path, sha256, size, dimensions, source, and role. | [] |
| logo_icon | True | present | asset_file_manifest.json | Actual icon PNG must be listed in asset_file_manifest.json. | [] |
| launch_image | True | present | asset_file_manifest.json | Actual launch PNG must be listed in asset_file_manifest.json. | [] |
| screenshots | True | present | asset_file_manifest.json | 4 real runtime/store screenshots are required; Markdown briefs do not count. | [] |
| store_copy | True | present | store_listing.md | Store copy generated from AppSpec. | [] |
| keywords | True | generated_spec_only | store_metadata.keywords | Keywords are generated or provided from AppSpec. | [] |
| privacy_policy | True | missing | store_metadata.privacy_policy_url | Must be a real reachable policy URL before store submission. | ['Missing privacy policy URL.'] |
| user_agreement | True | missing | store_metadata.user_agreement_url | Must be a real terms/user agreement URL before store submission. | ['Missing user agreement URL.'] |
| domain_h5_or_support_url_when_applicable | True | missing | store_metadata.domain_h5_url|support_url | Domain/H5 is optional only when not applicable; support URL is still required for review handoff. | ['Missing support URL or explicit domain/H5 non-applicability evidence.'] |
| permissions | True | present | permissions_privacy.md | Permissions and no-data posture documented. | [] |
| sdk_package_metadata | True | present | permissions_privacy.md | Declares Flutter framework only and no third-party SDKs. | [] |
| platform_specific_misinformation | True | present | manifest.json | Platform copy checked for known platform set. | [] |
| missing_evidence | True | needs_manual_review | metadata_bundle.json | All missing generated images, screenshots, legal URLs, and support/domain evidence are surfaced. | [] |
| manual_review_blockers | True | needs_manual_review | metadata_bundle.json | Manual-review blockers prevent a ready verdict. | [] |
