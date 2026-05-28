# Product-Tier UI Fix Plan — Handoff

**Date:** 2026-05-25
**Status:** Plan written, ready for `/gh:work` execution
**Repo:** wangrenzhu-ola/automated-flutter-app-generator

---

## Documents

- Tem **Plan:** `docs/plans/2026-05-25-001-fix-product-tier-ui-gaps-plan.md`
- Tem **Origin brainstorm:** `docs/brainstorms/2026-05-25-fix-product-tier-ui-gaps.md`
- Tem **PR #12 review handoff:** `docs/analysis/pr12-document-review-handoff.md`

---

## Issue Map

- Tem **Parent:** #9 — 提升 /gapp 默认 UI 质量
- Tem **Children (8 review gaps):** #129, #130, #131, #132, #133, #134, #135, #136
- Tem **Tracking issue:** to be created (this handoff session) — aggregates plan + 8 children
- Tem **Unrelated:** #128 (GCW Worker → Story-level AI Code Agent refactor) — explicitly NOT in scope

---

## Plan Summary

5 requirement clusters → 6 implementation units:

- Tem **U1** DetailPage 标签 domain 派生 → R1 / fixes #131
- Tem **U2** `_resolve_sample_data` 字段→图标 dispatch → R2 / fixes #136
- Tem **U3** Visual gate SKILL.md 阈值与 advisory 表述对齐 → R3 / fixes #129, #130
- Tem **U4** Smoke test 加 `dart analyze` (+ SKIP fallback) → R4 / fixes #134
- Tem **U5** 非 product-tier template stderr warning → R5 / fixes #135
- Tem **U6** 文档-代码一致性扫除 (rubric + SVG) → R5 / fixes #132, #133

---

## Key Decisions

- Tem **R4 method:** Option A (`dart analyze`); Dart SDK 3.11.5 confirmed local; CI availability is implementation-time check with SKIP fallback (does not fall back to Option B)
- Tem **CRM backward-compat:** existing CRM branch (customer + next_action) stays as highest-priority dispatch in both U1 and U2; new entity-derived branch sits below it
- Tem **Visual gate stays advisory:** `visual_check.py` keeps `sys.exit(0)`; transitioning to blocking is deferred to a separate issue
- Tem **No AppSpec schema change:** all units only read existing `visual` / `domain` fields
- Tem **Title Case derivation:** snake_case → `' '.join(p.capitalize() for p in field.split('_'))` inlined; rare-token edge cases verified at implementation time
- Tem **FIELD_ICON_MAP:** `severity → warning_amber, room → room, value → attach_money, status → circle_outlined, photo_required → photo_camera, condition → check_circle`
- Tem **No Color.withOpacity rewrite:** keep current usage; if `dart analyze` flags deprecation, use `--no-fatal-warnings`; cleanup is follow-up

---

## Acceptance (carried from origin)

- Tem `bash tests/test_smoke_product_tier.sh` passes (incl. `dart analyze` PASS or SKIP)
- Tem uk-snag-list: DetailPage labels match domain (Title/Room/Severity/Photo Required); list items not all `Icons.circle`
- Tem us-home-inventory: DetailPage labels match domain (Name/Room/Value/Photo Required); list items not all `Icons.circle`
- Tem CRM-pattern AppSpec: Customer/Next action/Follow-up log labels preserved (no regression)
- Tem `skills/flutter-visual-acceptance/SKILL.md` Severity Policy matches `visual_check.py` exactly
- Tem `git grep -E "(blocks merge|<\s*4/6|>=\s*4/6)"` returns zero hits (under skills/, docs/ active areas, README.md)
- Tem Non-product-tier template + visual/domain fields → stderr warning with prefix `[template-runtime] warning:`
- Tem `git grep -E "(layout, nav, typography|placeholder SVG)"` zero hits in active docs (excluding `docs/brainstorms/`, `docs/analysis/`)
- Tem PR description references this plan and lists fixed issue numbers for auto-close

---

## Sequencing Suggestion

- Tem U1 + U2 first (core feature fix; U2 depends on U1 for shared label/icon resolver style)
- Tem U4 after U1+U2 (so dart analyze runs against fixed main.dart, not noisy intermediate)
- Tem U3 + U6 docs-only (parallel with code work; review together)
- Tem U5 last (cosmetic warning; small surface)

---

## Residual Risks

- Tem CI Dart SDK availability — SKIP path mitigates but needs verification on first CI run
- Tem `Color.withOpacity` Flutter 3.27+ deprecation — handled via `--no-fatal-warnings`
- Tem `scaffold.py` / `generate.py` overlapping responsibility — out of scope, separate refactor
- Tem Title Case edge cases on rare field tokens — sanity-check both regression AppSpecs at implementation time

---

## Next Action

Run `/gh:work docs/plans/2026-05-25-001-fix-product-tier-ui-gaps-plan.md` in a fresh window. The plan, this handoff, and the tracking issue (link below) are sufficient context — no need to re-read the brainstorm unless an open question surfaces.

**Tracking issue:** #137 — https://github.com/wangrenzhu-ola/automated-flutter-app-generator/issues/137
