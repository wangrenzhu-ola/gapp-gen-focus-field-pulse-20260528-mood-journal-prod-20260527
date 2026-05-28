#!/usr/bin/env python3
"""
flutter-appspec-compiler: Compile natural language product intent into AppSpec YAML/JSON.

Usage:
    python compile.py "一句话需求描述" [--format yaml|json] [--output PATH]

Minimal implementation: rule-based extraction from Chinese/English one-liner.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import yaml

from safety_preflight import run_safety_preflight

# Category keyword mapping
CATEGORY_KEYWORDS = {
    "productivity": ["专注", "效率", "番茄", "todo", "task", "任务", "待办", "行动", "行动项", "客户", "拜访", "跟进", "销售", "运营", "现场", "笔记", "note", "focus", "timer", "productivity"],
    "utility": ["工具", "计算", "转换", "utility", "calculator", "converter", "tool"],
    "health_fitness": ["健康", "健身", "运动", "步数", "health", "fitness", "workout", "step"],
    "lifestyle": ["生活", "习惯", "日记", "lifestyle", "habit", "diary", "journal"],
    "entertainment": ["游戏", "娱乐", "quiz", "game", "entertainment", "fun"],
    "education": ["学习", "教育", "单词", "education", "learn", "study", "vocabulary"],
    "finance": ["记账", "财务", "预算", "finance", "budget", "expense"],
    "social": ["社交", "聊天", "social", "chat", "message"],
    "travel": ["旅行", "导航", "travel", "navigation", "map"],
    "food_drink": ["美食", "食谱", "菜谱", "food", "recipe", "drink", "cook"],
}

# Template inference heuristics
TEMPLATE_KEYWORDS = {
    "timer_tracker": ["计时", "番茄", "倒计时", "timer", "countdown", "tracker", "专注"],
    "single_tool_utility": ["工具", "计算", "转换", "tool", "calculator", "converter"],
    "list_detail": ["列表", "清单", "todo", "list", "note", "笔记", "记录", "任务", "待办", "行动", "行动项", "客户", "拜访", "跟进", "销售", "运营", "现场"],
    "quiz_game": ["问答", "测试", "quiz", "trivia", "game"],
    "media_viewer": ["图片", "视频", "viewer", "gallery", "media", "photo"],
    "form_submit": ["表单", "提交", "form", "submit", "feedback"],
}


def infer_category(intent: str) -> str:
    intent_lower = intent.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if kw in intent_lower:
                return category
    return "utility"


def infer_template(intent: str) -> str:
    intent_lower = intent.lower()
    for template, keywords in TEMPLATE_KEYWORDS.items():
        for kw in keywords:
            if kw in intent_lower:
                return template
    return "single_tool_utility"


def slugify(text: str) -> str:
    ascii_text = re.sub(r"[^a-z0-9\s]", "", text.lower())
    return re.sub(r"\s+", "_", ascii_text.strip())[:40] or "app"


FIELD_VISIT_CUSTOMER_TOKENS = ("客户", "customer")
FIELD_VISIT_ACTION_TOKENS = ("拜访", "跟进", "现场", "行动项", "下一步", "visit", "follow-up", "followup", "field sales")
RAW_PROMPT_PREFIXES = ("为", "生成", "创建", "做一个", "帮我", "需要", "please", "create", "generate", "build")


def is_field_visit_intent(intent: str) -> bool:
    intent_lower = intent.lower()
    has_customer = any(token in intent_lower for token in FIELD_VISIT_CUSTOMER_TOKENS)
    has_visit_action = any(token in intent_lower for token in FIELD_VISIT_ACTION_TOKENS)
    return has_customer and has_visit_action


def productized_display_name(intent: str, category: str, template: str) -> str:
    """Derive a store/UI-safe product name instead of truncating the raw prompt."""
    if is_field_visit_intent(intent):
        return "Customer Visit Pulse"
    intent_lower = intent.lower().strip()
    first_clause = re.split(r"[，,：:。.]", intent)[0].strip()
    raw_prompt_like = (
        len(first_clause) > 18
        or any(first_clause.lower().startswith(prefix) for prefix in RAW_PROMPT_PREFIXES)
        or any(prefix in intent_lower[:16] for prefix in RAW_PROMPT_PREFIXES)
    )
    if raw_prompt_like:
        if template == "list_detail":
            return "Action Pulse"
        if template == "timer_tracker":
            return "Focus Pulse"
        return f"{category.replace('_', ' ').title()} Kit"
    return first_clause[:30] or (slugify(intent).replace("_", " ").title() or "Generated App")


CATEGORY_COLORS = {
    "productivity": "#5C6BC0",
    "utility": "#1E88E5",
    "health_fitness": "#43A047",
    "lifestyle": "#8E24AA",
    "entertainment": "#FB8C00",
    "education": "#00ACC1",
    "finance": "#00897B",
    "social": "#E53935",
    "travel": "#3949AB",
    "food_drink": "#F4511E",
}

CATEGORY_DOMAIN_DEFAULTS = {
    "productivity": {
        "entities": [
            {"name": "Task", "icon": "check_circle", "fields": ["title", "due_date", "priority"]},
        ],
        "sample_data": [
            {"title": "Review project plan", "due_date": "Today", "priority": "High"},
            {"title": "Send weekly report", "due_date": "Tomorrow", "priority": "Medium"},
            {"title": "Organize workspace", "due_date": "This week", "priority": "Low"},
        ],
    },
    "health_fitness": {
        "entities": [
            {"name": "Workout", "icon": "fitness_center", "fields": ["name", "duration", "calories"]},
        ],
        "sample_data": [
            {"name": "Morning Run", "duration": "30 min", "calories": "320"},
            {"name": "Yoga Flow", "duration": "45 min", "calories": "180"},
            {"name": "HIIT Session", "duration": "20 min", "calories": "250"},
        ],
    },
    "finance": {
        "entities": [
            {"name": "Transaction", "icon": "account_balance_wallet", "fields": ["description", "amount", "category"]},
        ],
        "sample_data": [
            {"description": "Grocery shopping", "amount": "-$45.20", "category": "Food"},
            {"description": "Salary deposit", "amount": "+$3,200", "category": "Income"},
            {"description": "Electric bill", "amount": "-$78.50", "category": "Utilities"},
        ],
    },
    "lifestyle": {
        "entities": [
            {"name": "Item", "icon": "inventory_2", "fields": ["name", "category", "status"]},
        ],
        "sample_data": [
            {"name": "Living room lamp", "category": "Furniture", "status": "Good"},
            {"name": "Kitchen mixer", "category": "Appliance", "status": "Replace"},
            {"name": "Garden tools", "category": "Outdoor", "status": "Good"},
        ],
    },
}


def infer_visual(category: str) -> dict:
    """Infer visual styling from category."""
    return {
        "primary_color": CATEGORY_COLORS.get(category, "#1E88E5"),
        "style": "modern",
    }


def infer_domain(category: str) -> dict:
    """Infer domain entities and sample data from category."""
    defaults = CATEGORY_DOMAIN_DEFAULTS.get(category, CATEGORY_DOMAIN_DEFAULTS["productivity"])
    return defaults


def infer_domain_from_intent(intent: str, category: str) -> dict:
    intent_lower = intent.lower()
    if is_field_visit_intent(intent):
        return {
            "scenario": "field_sales_customer_visit_action_tracking",
            "entities": [
                {"name": "CustomerVisitAction", "icon": "groups", "fields": ["customer", "next_action", "priority", "due_date", "status", "follow_up_note"]},
            ],
            "sample_data": [
                {"customer": "ACME Retail", "next_action": "Confirm pilot schedule", "priority": "High", "due_date": "Today", "status": "Waiting customer", "follow_up_note": "Send revised quote before 16:00"},
                {"customer": "BrightMart Ops", "next_action": "Book store walkthrough", "priority": "Medium", "due_date": "Tomorrow", "status": "Visit planned", "follow_up_note": "Bring checklist and shelf photos"},
                {"customer": "Northwind Logistics", "next_action": "Close action items", "priority": "High", "due_date": "Friday", "status": "In follow-up", "follow_up_note": "Owner: field sales; include ops summary"},
            ],
            "kpis": [["Visits", "18"], ["Due Today", "6"], ["Closed", "72%"]],
            "required_ui_signals": ["Customer", "Next action", "Priority", "Due", "Status", "Follow-up log"],
        }
    if any(token in intent_lower for token in ["snag", "inspection", "handover", "defect", "apartment"]):
        return {
            "entities": [
                {"name": "Snag", "icon": "construction", "fields": ["room", "defect", "severity", "status"]},
            ],
            "sample_data": [
                {"title": "Kitchen cabinet hinge", "subtitle": "High severity · Open"},
                {"title": "Bedroom wall scuff", "subtitle": "Medium severity · In review"},
                {"title": "Bathroom sealant gap", "subtitle": "Low severity · Fixed"},
            ],
        }
    return infer_domain(category)


def _product_pages(display_name: str, intent: str, template: str) -> list[dict]:
    if template in {"list_detail", "single_tool_utility"}:
        return [
            {"id": "dashboard", "title": "Dashboard", "purpose": f"Overview, KPI cards, and next action for {display_name}."},
            {"id": "items", "title": "Items", "purpose": f"Browse the core records from: {intent}"},
            {"id": "detail", "title": "Detail", "purpose": "Inspect one record, status, notes, and recommended follow-up."},
            {"id": "settings", "title": "Settings", "purpose": "Local-only preferences and about/support entry."},
        ]
    return [{"id": "home", "title": display_name, "purpose": f"主页: {intent}"}]


def _product_flows(template: str) -> list[dict]:
    if template in {"list_detail", "single_tool_utility"}:
        return [
            {"id": "main_flow", "steps": ["open_dashboard", "review_kpis", "open_items", "inspect_detail", "mark_status"]},
            {"id": "planning_flow", "steps": ["open_dashboard", "choose_next_action", "update_priority", "review_progress"]},
        ]
    return [{"id": "main_flow", "steps": ["open_home", "interact", "see_result"]}]


def compile_appspec(intent: str) -> dict:
    """Compile a one-sentence intent into an AppSpec dict."""
    name = slugify(intent) or "unnamed_app"
    category = infer_category(intent)
    template = infer_template(intent)

    # Productized display name: never truncate a raw prompt into store/UI title.
    display_name = productized_display_name(intent, category, template)
    pages = _product_pages(display_name, intent, template)
    flows = _product_flows(template)

    appspec = {
        "version": 1,
        "name": name,
        "app": {
            "display_name": display_name,
            "category": category,
            "template": template,
            "platforms": ["android"],
            "bundle_id_hint": f"com.example.{name.replace('_', '')}",
        },
        "user_value": intent,
        "pages": pages,
        "flows": flows,
        "permissions": [],
        "assets": {
            "icon": "required",
            "launch_image": "required",
            "screenshots_min": 4 if len(pages) >= 2 else 3,
        },
        "store_metadata": {
            "short_description": intent[:80],
            "privacy_notes": "No account required. No tracking. Minimal data collection.",
            "keywords": [category.replace("_", " "), template.replace("_", " "), "flutter"],
            "privacy_policy_url": "",
            "user_agreement_url": "",
            "support_url": "",
            "domain_h5_url": "",
        },
        "acceptance": [
            "app builds an APK without errors",
            "APK opens to home screen",
            "core user flow completes successfully",
        ],
        "visual": infer_visual(category),
        "domain": infer_domain_from_intent(intent, category),
    }
    if len(pages) >= 2:
        appspec["acceptance"] = [
            "app builds an APK without errors",
            "APK opens to product dashboard with KPI cards",
            "bottom navigation exposes dashboard, list, and settings surfaces",
            "core list/detail flow completes successfully",
        ]
    return appspec


def main():
    parser = argparse.ArgumentParser(description="Compile product intent into Flutter AppSpec")
    parser.add_argument("intent", help="One-sentence product intent")
    parser.add_argument("--format", choices=["yaml", "json"], default="yaml")
    parser.add_argument("--output", "-o", help="Output file path (default: stdout)")
    parser.add_argument("--safety-report", help="Write safety report MD to this path")
    parser.add_argument(
        "--security-review-enabled",
        choices=["true", "false"],
        default="true",
        help="Run full Audit Security Team review when true; run minimum red-line checks only when false.",
    )
    args = parser.parse_args()

    appspec = compile_appspec(args.intent)

    # Run safety preflight gate
    safety_result = run_safety_preflight(
        args.intent,
        appspec,
        security_review_enabled=args.security_review_enabled == "true",
    )
    appspec["safety_review"] = safety_result["safety_review"]
    appspec["topic_strategy"] = safety_result["topic_strategy"]

    if args.safety_report:
        Path(args.safety_report).write_text(safety_result["safety_report_md"], encoding="utf-8")
        print(f"Safety report written to {args.safety_report}", file=sys.stderr)

    if args.format == "json":
        output = json.dumps(appspec, indent=2, ensure_ascii=False)
    else:
        output = yaml.safe_dump(appspec, allow_unicode=True, default_flow_style=False, sort_keys=False)

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"AppSpec written to {args.output}", file=sys.stderr)
    else:
        print(output)

    # SECURITY: gate enforcement -- non-zero exit prevents downstream phases
    if safety_result["gate_decision"] == "block":
        print(
            f"BLOCKED: Safety preflight gate triggered (risk_level={safety_result['safety_review']['risk_level']}). "
            f"Manual review required.",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
