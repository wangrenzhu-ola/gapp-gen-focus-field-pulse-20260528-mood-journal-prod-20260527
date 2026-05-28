# Metadata Bundle

| field | value | source | source_ref | evidence_status | reviewer_status | blockers |
| --- | --- | --- | --- | --- | --- | --- |
| app_display_name | 帮助用户用番茄钟保持专注 | appspec | app.display_name | generated_from_spec | ready | [] |
| internal_slug | 帮助用户用番茄钟保持专注 | appspec | name | generated_from_spec | ready | [] |
| bundle_id_hint | com.example.帮助用户用番茄钟保持专注 | appspec | app.bundle_id_hint | generated_from_spec | ready | [] |
| category | productivity | appspec | app.category | generated_from_spec | ready | [] |
| template | timer_tracker | appspec | app.template | generated_from_spec | ready | [] |
| platforms | ['android'] | appspec | app.platforms | generated_from_spec | ready | [] |
| short_description | 帮助用户用番茄钟保持专注 | appspec | store_metadata.short_description | generated_from_spec | ready | [] |
| long_description | store_listing.md | review_asset | store_listing.md | generated_from_spec | ready | [] |
| keywords | ['productivity', 'utility', 'flutter'] | appspec | store_metadata.keywords | generated_from_spec | ready | [] |
| privacy_notes | No account required. No tracking. Minimal data collection. | appspec | store_metadata.privacy_notes | generated_from_spec | ready | [] |
| permissions | [] | appspec | permissions | generated_from_spec | ready | [] |
| icon_status | required | appspec | assets.icon | generated_from_spec | needs_manual_review | ['Icon spec generated; actual image asset still requires generation/readback.'] |
| launch_image_status | required | appspec | assets.launch_image | generated_from_spec | needs_manual_review | ['Launch image spec generated; actual image asset still requires generation/readback.'] |
| screenshots_status | briefs_generated | review_asset | screenshots/scene_01.md | generated_from_spec | needs_manual_review | ['Screenshot briefs generated; actual screenshots require device/emulator capture.'] |
| sdk_package_metadata | Flutter framework only; no third-party SDKs declared | derived | permissions_privacy.md | generated_from_spec | ready | [] |
| matched_kb_refs | [] | missing | safety_review.matched_kb_refs | missing | needs_manual_review | ['Enterprise KB refs must be source-readback verified before acceptance.'] |
| privacy_policy_url |  | missing | store_metadata.privacy_policy_url | missing | blocked | ['Missing verified URL; provide a real source before QA/Security signoff.'] |
| user_agreement_url |  | missing | store_metadata.user_agreement_url | missing | blocked | ['Missing verified URL; provide a real source before QA/Security signoff.'] |
| support_url |  | missing | store_metadata.support_url | missing | blocked | ['Missing verified URL; provide a real source before QA/Security signoff.'] |
| domain_h5_url |  | missing | store_metadata.domain_h5_url | not_applicable | not_applicable | ['No domain/H5 URL declared; acceptable only when not applicable to this app.'] |
