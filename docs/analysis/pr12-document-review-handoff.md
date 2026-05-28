# PR #12 Document Review — Handoff

**Date:** 2026-05-25
**Reviewed:** PR #12 feat: product-tier UI quality for /gapp generated Flutter apps
**Status:** Merged (read-only review)
**Parent Issue:** #9 (P1: 提升 /gapp 默认 UI 质量)

---

## Summary

5 reviewers (coherence, feasibility, product-lens, design-lens, adversarial) produced 18 actionable findings and 1 FYI observation. 8 follow-up issues created on GitHub.

---

## Created Issues (actionable follow-ups)

### P1

| Issue | Title | Key problem |
|-------|-------|-------------|
| #129 | SKILL.md visual acceptance thresholds don't match visual_check.py | Doc says 4/6 PASS; code says 5/6 PASS, 3/6 WARN, <3 FAIL |
| #130 | "blocks merge" claim contradicts "advisory in CI" and SKILL.md | Three contradictory statements + sys.exit(0) always |
| #131 | DetailPage hardcodes CRM labels for all domains | "Customer", "Next action", "Follow-up log" shown for snag-list/inventory apps |

### P2

| Issue | Title | Key problem |
|-------|-------|-------------|
| #132 | Rubric dimension names don't match code | PR says (layout, nav, typography, color, assets, UX); code checks (hero_presence, kpi_density, domain_items, visual_layers, multi_page, copy_quality) |
| #133 | "placeholder SVGs" claim vs markdown output | generate_assets.py produces .md specs not SVGs |
| #134 | Smoke test skips schema validation/compilation | Test plan claims "schema → compile → generate" but test only does generate + visual check |
| #135 | Template activation qualifier undocumented | Only list_detail/single_tool_utility get product-tier; no warning for others |
| #136 | Sample data generic fallback drops domain fields | _resolve_sample_data only handles CRM-pattern; both regression AppSpecs get Icons.circle |

---

## Skipped findings (strategic/design scope — not issued)

These are real concerns that require broader design decisions rather than point fixes:

1. **Single fixed layout for all domains** — all product-tier apps get identical hero+KPI+list dashboard. Trades "looks like demo" for "looks like every other generated app"
2. **Source-code-level validation** — visual gate checks regex patterns in Dart source, cannot validate rendered appearance
3. **Navigation ignores AppSpec pages array** — always generates Home/Items/Settings regardless of page definitions
4. **Runtime consumption of visual assets** — Issue #9 root cause 2 (brand assets not consumed by running UI) remains unaddressed
5. **Visual gate incompatible with non-product-tier templates** — scores 1/6 FAIL for timer_tracker etc.
6. **No empty/first-run state** — KPI cards show hardcoded values on fresh install
7. **"Get Started" CTA has empty onPressed** — primary action button does nothing
8. **No responsive/accessibility spec** — KPI row on narrow phones, no Semantics widgets
9. **Settings items non-functional** — Appearance/About have empty handlers
10. **Circular self-validation** — smoke test generates + checks own output (structurally guaranteed to pass)

---

## Key architectural tensions to resolve

1. **Advisory vs blocking gate:** The team must decide whether the visual acceptance gate should block. Currently all evidence says it doesn't (and can't), but documentation claims it does.

2. **Domain-aware vs universal template:** The current approach generates one layout for all apps. The original complaint ("looks like demo") may recur as "looks like every other generated app." Needs a decision on variant count.

3. **Code-pattern checking vs rendered-output validation:** The visual gate can never catch spacing, density, or "feels like demo" issues at the regex level. A path toward screenshot-based or rendered-output evaluation should be planned.

---

## Residual risks (below confidence threshold)

- `Color.withOpacity()` deprecated in Flutter 3.27+ — future lint warnings
- scaffold.py and generate.py coexist with overlapping responsibility
- Hardcoded CATEGORY_KPI_DEFAULTS / CATEGORY_SAMPLE_DATA_DEFAULTS create per-domain maintenance surface
- visual.style field defined in schema but has no effect on generation

---

## Deferred questions

- What is the intended relationship between scaffold.py and generate.py?
- Has anyone tested generated output on a real device vs old output?
- Generated code uses static const lists — no runtime CRUD despite AppSpec defining interactive flows
- When will the visual gate transition from advisory to blocking?
- How should the template handle apps with >3 pages defined in AppSpec?

---

## Next phase suggestion

The natural next step is to pick from the created issues and execute fixes. Recommended priority order:

1. **#130 + #129** (gate contradiction + threshold mismatch) — quick doc/code alignment
2. **#131 + #136** (DetailPage CRM labels + sample data fallback) — directly improves product-tier quality for non-CRM domains
3. **#134** (smoke test coverage gap) — adds real compilation validation

To start in a new window:
```
gh issue view 129 --repo wangrenzhu-ola/automated-flutter-app-generator
```
