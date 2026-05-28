# Project Governance — 巨风灵光

`/gapp` remains the legacy/engineering alias for command compatibility.

## Source of Truth

- Parent Epic: `wangrenzhu-ola/ai-infra-demand-pool#122`
- Implementation repo: `wangrenzhu-ola/automated-flutter-app-generator`
- Story issues remain in demand-pool until a dedicated implementation issue split is needed.

## Phase Gates

1. **AppSpec Gate**
   - Natural language request is compiled into deterministic `AppSpec`.
   - Required fields: app identity, category/template, pages, flows, data model, permissions, assets, store metadata, acceptance criteria.
   - No implementation starts when required AppSpec fields are missing.

2. **Flutter Runtime Gate**
   - Generated app is a real Flutter project, not screenshots-only output.
   - Must pass static analysis or record explicit blockers.
   - MVP must include at least one complete user scenario.

3. **Review Assets Gate**
   - Assets must match actual app behavior and UI.
   - Store text, screenshots, permissions, and privacy notes must be consistent.
   - Avoid Android/App Store cross-platform misinformation.
   - QA/Security handoff requires `metadata_bundle`, `material_pack_precheck`, and `consistency_risks`.
   - Do not fabricate privacy policy, user agreement, support, domain/H5, generated image, or real screenshot evidence; record missing evidence as blockers.

4. **APK Gate**
   - Build logs and artifact metadata are mandatory.
   - APK must be installable or the run is blocked with a concrete bug.
   - Size anomalies are self-solvable engineering blockers; diagnose before escalation.

5. **Black-box Acceptance Gate**
   - Installation, startup, first interaction, screenshots/logs must be captured.
   - Failure opens a bug Story and routes back to GCW quick.
   - No final done without black-box evidence.

## Skill Promotion Rule

Phase skills live in this repo while stabilizing. Once a phase is repeatedly useful and has evidence, promote it to `wangrenzhu-ola/infra-hermes-core-skills` via Issue + PR, then deploy/readback active skill.
