# Flutter Visual Acceptance (P6)

## Purpose
Source-code-based visual quality gate that checks generated main.dart for product-tier UI indicators.

## Trigger
Run after template-runtime generation (P6 phase).

## Input
- Path to generated `lib/main.dart`

## Output
- `visual_quality_report.json` with verdict (PASS/WARN/FAIL), score, and per-check results

## Checks
| Check | Method | Pass threshold |
|-------|--------|---------------|
| Hero presence | grep for gradient or large-text card combo | 1+ match |
| KPI density | count Card widgets in home section | >= 2 |
| Domain items | count sample data list items | >= 3 |
| Visual layers | count distinct color references | >= 3 |
| Multi-page | grep for NavigationBar | present |
| Copy quality | check for placeholder text (Lorem, TODO, Add item...) | 0 matches |

> **Naming note.** The six checks above are the canonical dimensions; refer to
> them by these exact names. Early drafts used a different six-name set
> (layout / nav / typography / color / assets / UX) — that wording is incorrect
> and must not appear in docs, PR descriptions, or code comments. The gate
> emits markdown briefs and JSON reports only; do not describe its output as
> SVG placeholders.

## Severity Policy
The gate is **advisory** today: `visual_check.py` always exits with code `0`
regardless of verdict, so a bad score does not gate the merge. Verdicts come
from the score emitted in the JSON report:

- Score `>= 5/6` → `PASS`
- Score `3/6` or `4/6` → `WARN`
- Score `< 3/6` → `FAIL`

To promote the gate from advisory to gating, two prerequisites must be met:
1. CI runners must have a Flutter SDK available so `dart analyze` (smoke test
   step) is exercised as PASS instead of SKIP across all template paths.
2. At least three product-tier templates (`list_detail`, `single_tool_utility`,
   plus a third reference) consistently land at `PASS` over a stabilization
   window. Until then the gate stays advisory and we surface failures via PR
   review notes only.

## Usage
```bash
python visual_check.py <path_to_main_dart> [--output PATH]
```
