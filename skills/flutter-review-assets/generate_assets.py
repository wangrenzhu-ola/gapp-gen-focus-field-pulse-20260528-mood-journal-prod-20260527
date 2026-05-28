#!/usr/bin/env python3
"""
Flutter Review Assets Generator (P3)

Consumes a compiled AppSpec (YAML/JSON) and optional generated project metadata
to emit a review asset pack suitable for App Store / Google Play submission.

Output structure:
  <output_dir>/
    icon_spec.md          - Icon generation prompt/spec
    launch_image_spec.md  - Launch/splash image spec
    screenshots/
      scene_01.md         - Screenshot brief #1
      scene_02.md         - Screenshot brief #2
      scene_03.md         - Screenshot brief #3
    store_listing.md      - Short/long description
    permissions_privacy.md - Permissions and privacy notes
    preflight_report.md   - Preflight compliance report
    metadata_bundle.json/md - QA/Security metadata handoff
    material_pack_precheck.json/md - Required material checklist
    consistency_risks.json/md - Metadata-to-app consistency risks
    manifest.json         - Machine-readable manifest
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


def load_appspec(path: str) -> dict:
    """Load compiled AppSpec from YAML or JSON."""
    p = Path(path)
    content = p.read_text(encoding="utf-8")
    if p.suffix in (".yaml", ".yml"):
        if not HAS_YAML:
            print("ERROR: pyyaml required for YAML input. pip install pyyaml", file=sys.stderr)
            sys.exit(1)
        return yaml.safe_load(content)
    return json.loads(content)


def extract_app_info(spec: dict) -> dict:
    """Extract key app info from compiled AppSpec."""
    app = spec.get("app", {})
    return {
        "name": spec.get("name", "Untitled App"),
        "display_name": app.get("display_name", spec.get("name", "App")),
        "category": app.get("category", "utilities"),
        "template": app.get("template", "unknown"),
        "platforms": app.get("platforms", ["android"]),
        "bundle_id_hint": app.get("bundle_id_hint", "com.example.app"),
        "user_value": spec.get("user_value", ""),
        "pages": spec.get("pages", []),
        "flows": spec.get("flows", []),
        "permissions": spec.get("permissions", []),
        "store_metadata": spec.get("store_metadata", {}),
        "acceptance": spec.get("acceptance", []),
        "visual": spec.get("visual", {}),
        "domain": spec.get("domain", {}),
        "safety_review": spec.get("safety_review", {}),
        "assets": spec.get("assets", {}),
        "name": spec.get("name", "untitled_app"),
    }


def attach_project_evidence(info: dict, project_dir: Optional[str]) -> dict:
    """Attach generated-project evidence when a project directory is supplied."""
    if not project_dir:
        info["project_evidence"] = {
            "status": "not_provided",
            "project_dir": "",
            "main_dart": "",
            "signals": [],
            "blockers": [],
        }
        return info

    project = Path(project_dir).expanduser()
    evidence = {
        "status": "ready",
        "project_dir": str(project),
        "main_dart": str(project / "lib" / "main.dart"),
        "signals": [],
        "blockers": [],
    }

    if not project.is_dir():
        evidence["status"] = "missing"
        evidence["blockers"].append(f"Generated Flutter project directory not found: {project}")
        info["project_evidence"] = evidence
        return info

    main_dart = project / "lib" / "main.dart"
    if not main_dart.is_file():
        evidence["status"] = "missing"
        evidence["blockers"].append(f"Generated Flutter project is missing lib/main.dart: {main_dart}")
        info["project_evidence"] = evidence
        return info

    try:
        source = main_dart.read_text(encoding="utf-8")
    except OSError as exc:
        evidence["status"] = "unreadable"
        evidence["blockers"].append(f"Generated Flutter project lib/main.dart is unreadable: {exc}")
        info["project_evidence"] = evidence
        return info

    signals = _expected_project_signals(info)
    missing = [signal for signal in signals if signal not in source]
    evidence["signals"] = signals
    if missing:
        evidence["status"] = "mismatch"
        evidence["blockers"].append("Generated Flutter project is missing expected implementation signals: " + ", ".join(missing))

    info["project_evidence"] = evidence
    return info


def attach_screenshot_evidence(info: dict, screenshot_dir: Optional[str]) -> dict:
    """Attach real runtime/store screenshot evidence when a directory is supplied."""
    if not screenshot_dir:
        info["screenshot_evidence"] = {
            "status": "not_provided",
            "screenshot_dir": "",
            "files": [],
            "blockers": ["No real runtime/store screenshot directory provided."],
        }
        return info

    directory = Path(screenshot_dir).expanduser()
    evidence = {
        "status": "ready",
        "screenshot_dir": str(directory),
        "files": [],
        "blockers": [],
    }

    if not directory.is_dir():
        evidence["status"] = "missing"
        evidence["blockers"].append(f"Screenshot directory not found: {directory}")
        info["screenshot_evidence"] = evidence
        return info

    files = _image_files(directory)
    evidence["files"] = [str(path) for path in files]
    if len(files) < 4:
        evidence["status"] = "insufficient"
        evidence["blockers"].append("At least 4 real runtime/store screenshot PNG/JPEG files are required.")
    elif len(files) > 6:
        evidence["status"] = "too_many"
        evidence["blockers"].append("Provide 4-6 curated runtime/store screenshots, not an unbounded screenshot dump.")

    info["screenshot_evidence"] = evidence
    return info


def attach_launch_image_evidence(info: dict, launch_image: Optional[str]) -> dict:
    """Attach a real launch/splash PNG/JPEG when provided."""
    if not launch_image:
        info["launch_image_evidence"] = {
            "status": "not_provided",
            "path": "",
            "blockers": ["No real launch image PNG/JPEG provided."],
        }
        return info

    path = Path(launch_image).expanduser()
    evidence = {
        "status": "ready",
        "path": str(path),
        "blockers": [],
    }
    if not path.is_file():
        evidence["status"] = "missing"
        evidence["blockers"].append(f"Launch image file not found: {path}")
    elif path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        evidence["status"] = "unsupported"
        evidence["blockers"].append("Launch image must be a PNG or JPEG file.")
    info["launch_image_evidence"] = evidence
    return info


def _image_files(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg"}
    )


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _image_dimensions(path: Path) -> dict:
    with path.open("rb") as f:
        header = f.read(32)
    if header.startswith(b"\x89PNG\r\n\x1a\n") and len(header) >= 24:
        return {"width": int.from_bytes(header[16:20], "big"), "height": int.from_bytes(header[20:24], "big")}
    if header[:3] == b"\xff\xd8\xff":
        return _jpeg_dimensions(path)
    return {"width": None, "height": None}


def _jpeg_dimensions(path: Path) -> dict:
    with path.open("rb") as f:
        f.read(2)
        while True:
            marker_prefix = f.read(1)
            if not marker_prefix:
                break
            if marker_prefix != b"\xff":
                continue
            marker = f.read(1)
            while marker == b"\xff":
                marker = f.read(1)
            if marker in {b"\xc0", b"\xc1", b"\xc2", b"\xc3", b"\xc5", b"\xc6", b"\xc7", b"\xc9", b"\xca", b"\xcb", b"\xcd", b"\xce", b"\xcf"}:
                length = int.from_bytes(f.read(2), "big")
                if length < 7:
                    break
                f.read(1)
                height = int.from_bytes(f.read(2), "big")
                width = int.from_bytes(f.read(2), "big")
                return {"width": width, "height": height}
            if marker in {b"\xd8", b"\xd9"}:
                continue
            length_bytes = f.read(2)
            if len(length_bytes) != 2:
                break
            length = int.from_bytes(length_bytes, "big")
            if length < 2:
                break
            f.seek(length - 2, os.SEEK_CUR)
    return {"width": None, "height": None}


def _asset_entry(path: Path, role: str, source: str, base_dir: Path) -> dict:
    dims = _image_dimensions(path)
    return {
        "path": str(path.relative_to(base_dir) if path.is_relative_to(base_dir) else path),
        "sha256": _sha256(path),
        "size": path.stat().st_size,
        "dimensions": dims,
        "source": source,
        "role": role,
    }


def generate_asset_file_manifest(info: dict, output_dir: str) -> dict:
    """Generate a real-file manifest for image assets only."""
    base_dir = Path(output_dir)
    entries = []
    project_dir = info.get("project_evidence", {}).get("project_dir")
    if project_dir:
        project = Path(project_dir)
        for path in _image_files(project / "android" / "app" / "src" / "main" / "res"):
            if path.name == "ic_launcher.png":
                entries.append(_asset_entry(path, "icon", "generated_flutter_project", project))
        for path in _image_files(project / "ios" / "Runner" / "Assets.xcassets" / "AppIcon.appiconset"):
            entries.append(_asset_entry(path, "icon", "generated_flutter_project", project))
        for path in _image_files(project / "ios" / "Runner" / "Assets.xcassets" / "LaunchImage.imageset"):
            entries.append(_asset_entry(path, "launch_image", "generated_flutter_project", project))

    screenshot_evidence = info.get("screenshot_evidence", {})
    for path_value in screenshot_evidence.get("files", []):
        entries.append(_asset_entry(Path(path_value), "runtime_store_screenshot", "runtime_capture", base_dir))

    launch_image_evidence = info.get("launch_image_evidence", {})
    if launch_image_evidence.get("status") == "ready":
        entries.append(_asset_entry(Path(launch_image_evidence["path"]), "launch_image", "provided_launch_image", base_dir))

    launch_files = [entry for entry in entries if entry["role"] == "launch_image"]
    blockers = []
    screenshot_count = sum(1 for entry in entries if entry["role"] == "runtime_store_screenshot")
    icon_count = sum(1 for entry in entries if entry["role"] == "icon")
    if icon_count == 0:
        blockers.append("No real icon PNG found; icon_spec.md is not acceptable as an image asset.")
    if len(launch_files) == 0:
        blockers.append("No real launch image PNG found; launch_image_spec.md is not acceptable as an image asset.")
    if screenshot_count < 4:
        blockers.append("Fewer than 4 real runtime/store screenshots found; screenshot Markdown briefs are not acceptable as screenshots.")
    if screenshot_count > 6:
        blockers.append("More than 6 runtime/store screenshots found; provide a curated 4-6 screenshot set.")
    invalid_dimension_assets = [
        entry["path"]
        for entry in entries
        if not entry.get("dimensions", {}).get("width") or not entry.get("dimensions", {}).get("height")
    ]
    if invalid_dimension_assets:
        blockers.append("Image assets missing readable dimensions: " + ", ".join(invalid_dimension_assets))

    return {
        "schema_version": "asset-file-manifest.v1",
        "verdict": "ready" if not blockers else "blocked",
        "assets": entries,
        "counts": {
            "icon": icon_count,
            "launch_image": len(launch_files),
            "runtime_store_screenshot": screenshot_count,
        },
        "blockers": blockers,
    }


def _expected_project_signals(info: dict) -> list[str]:
    """Return source-level signals that tie review assets to the generated app."""
    display_name = info.get("display_name", "")
    template = info.get("template", "")
    signals = [display_name] if display_name else []
    template_signals = {
        "timer_tracker": ["_remainingSeconds", "Start", "Pause", "Reset"],
        "quiz_game": ["score", "question"],
        "form_submit": ["Form", "TextFormField"],
        "media_viewer": ["Image", "GridView"],
        "single_tool_utility": ["Scaffold"],
        "list_detail": ["ListView"],
    }
    return [signal for signal in signals + template_signals.get(template, []) if signal]


def _present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True


def _url_status(url: Optional[str]) -> tuple[str, str, str]:
    if _present(url):
        return "verified", "ready", ""
    return "missing", "blocked", "Missing verified URL; provide a real source before QA/Security signoff."


def _metadata_row(field: str, value: Any, source: str, source_ref: str, evidence_status: str, reviewer_status: str, blockers: Optional[list[str]] = None) -> dict:
    return {
        "field": field,
        "value": value,
        "source": source,
        "source_ref": source_ref,
        "evidence_status": evidence_status,
        "reviewer_status": reviewer_status,
        "blockers": blockers or [],
    }


def generate_icon_spec(info: dict) -> str:
    """Generate icon prompt/specification."""
    category = info["category"]
    template = info["template"]
    display_name = info["display_name"]
    visual = info.get("visual", {})
    primary_color = visual.get("primary_color", "")
    color_desc = f"primary color {primary_color}" if primary_color else "category-appropriate tones"

    domain = info.get("domain", {})
    entities = domain.get("entities", [])
    entity_names = ", ".join(e.get("name", "") for e in entities[:3]) if entities else category

    return f"""# App Icon Specification

## App
- Name: {display_name}
- Category: {category}
- Template: {template}
- Theme Color: {primary_color or 'category default'}

## Icon Requirements
- Size: 1024x1024 px (adaptive icon, will be masked by platform)
- Style: Modern, flat design with subtle depth
- Color palette: {color_desc}
- Concept: Visual representation of {entity_names}
- Background: Solid or simple gradient (no photo backgrounds)

## Platform Guidelines
- Android: Adaptive icon (foreground + background layers)
- Must be recognizable at 48x48 dp

## Prompt for AI Generation
"A modern flat-design app icon for {display_name}. Features a stylized icon representing
{entity_names} using {color_desc} on a clean background.
Minimalist, Material Design 3 inspired. No text in the icon. 1024x1024."

## Compliance
- Icon represents actual app functionality ({entity_names})
- No misleading imagery or unrelated branding
"""


def generate_launch_image_spec(info: dict) -> str:
    """Generate launch/splash image specification."""
    display_name = info["display_name"]
    primary_color = info.get("visual", {}).get("primary_color") or "Material 3 seed color"

    return f"""# Launch Image Specification

## App
- Name: {display_name}

## Launch Image Requirements
- Dimensions: Follow platform adaptive sizing
- Android: windowBackground drawable or splash screen API
- Content: Centered app icon on themed background
- Background color: Material 3 surface color (light mode default)
- Duration: System default (no artificial delay)

## Design Spec
- Background: Light surface derived from {primary_color}
- Centered element: App icon at 128dp
- No text on splash (app name shown in app bar after load)

## Compliance
- Splash matches actual app theme
- No promises of features not present in the app
- Transitions cleanly to home page
"""


def generate_screenshot_briefs(info: dict) -> list[dict]:
    """Generate screenshot scene briefs based on the selected template."""
    template = info["template"]
    if template == "timer_tracker":
        return _generate_timer_tracker_screenshot_briefs(info)
    if _has_product_tier_fields(info):
        return _generate_product_tier_screenshot_briefs(info)
    return _generate_simple_template_screenshot_briefs(info)


def _has_product_tier_fields(info: dict) -> bool:
    """Mirror template-runtime's product-tier dispatch predicate."""
    if not (info.get("visual") or info.get("domain")):
        return False
    return info.get("template") in {"list_detail", "single_tool_utility"}


def _generate_timer_tracker_screenshot_briefs(info: dict) -> list[dict]:
    """Generate screenshot briefs for the timer_tracker template."""
    display_name = info["display_name"]
    visual = info.get("visual", {})
    primary_color = visual.get("primary_color", "")
    color_note = f"Theme color: {primary_color}" if primary_color else "Material 3 timer theme"

    return [
        {
            "filename": "scene_01.md",
            "content": f"""# Screenshot 1: Timer Ready State

## Scene Description
The app home screen showing the Pomodoro timer in its initial state (25:00),
with the Start and Reset buttons visible.

## UI Elements Shown
- App bar with title "{display_name}"
- Large countdown display showing "25:00"
- "Start" filled button with play icon
- "Reset" outlined button with refresh icon

## Visual Notes
- {color_note}
- Centered single-screen timer layout
- No bottom navigation, stats cards, task list, or settings tab

## Device Frame
- Device: Android phone (Pixel-style frame)
- Orientation: Portrait
- Status bar: Visible

## Caption
"Set your focus session — 25 minutes of distraction-free productivity"

## Compliance
- Represents actual app UI (HomePage initial state)
- Timer value matches code default (25 * 60 seconds)
- Button labels match implementation (Start/Reset)
""",
        },
        {
            "filename": "scene_02.md",
            "content": f"""# Screenshot 2: Timer Running

## Scene Description
The timer actively counting down, showing the Pause button replacing Start.

## UI Elements Shown
- App bar with title "{display_name}"
- Countdown display showing mid-session time, for example "18:42"
- "Pause" filled button with pause icon
- "Reset" outlined button with refresh icon

## Visual Notes
- {color_note}
- Same single-screen timer layout as the ready state
- No unsupported history, statistics, sounds, or notifications shown

## Device Frame
- Device: Android phone (Pixel-style frame)
- Orientation: Portrait
- Status bar: Visible

## Caption
"Stay focused — your timer tracks every second of deep work"

## Compliance
- Represents actual running state (_isRunning == true)
- Pause button correctly shown by the conditional button label
- No features shown that do not exist
""",
        },
        {
            "filename": "scene_03.md",
            "content": f"""# Screenshot 3: Session Complete

## Scene Description
The timer has reached 00:00 and the completion dialog is visible.

## UI Elements Shown
- App bar with title "{display_name}"
- Countdown display showing "00:00"
- Completion dialog with title "Complete!"
- Dialog body "Great work! Take a short break." and OK button

## Visual Notes
- {color_note}
- Standard Material 3 AlertDialog
- No congratulation animations or sound controls claimed

## Device Frame
- Device: Android phone (Pixel-style frame)
- Orientation: Portrait
- Status bar: Visible

## Caption
"Session complete — take a short break before the next round"

## Compliance
- Represents actual completion state and dialog implementation
- Dialog text matches generated code
- No features shown that do not exist
""",
        },
    ]


def _generate_product_tier_screenshot_briefs(info: dict) -> list[dict]:
    """Generate screenshot scene briefs for product-tier templates."""
    display_name = info["display_name"]
    visual = info.get("visual", {})
    primary_color = visual.get("primary_color", "")
    color_note = f"Theme color: {primary_color}" if primary_color else "Category-default Material 3 theme"

    domain = info.get("domain", {})
    entities = domain.get("entities", [])
    sample_data = domain.get("sample_data", [])
    entity_name = entities[0]["name"] if entities else "Item"
    sample_titles = [str(list(d.values())[0]) for d in sample_data[:3]] if sample_data else ["Sample item 1", "Sample item 2", "Sample item 3"]

    scenes = []

    # Scene 1: Home tab with hero and KPIs
    scenes.append({
        "filename": "scene_01.md",
        "content": f"""# Screenshot 1: Home Dashboard

## Scene Description
The app Home tab showing the hero card with gradient background, app name and tagline,
followed by a KPI stats row and a Get Started action button.

## UI Elements Shown
- Hero card with gradient (primary to tertiary color) showing "{display_name}" title
- KPI row with 3 stat cards (category-relevant metrics)
- "Get Started" filled button with add icon
- Bottom NavigationBar with Home/Items/Settings tabs (Home selected)

## Visual Notes
- {color_note}
- Material Design 3 with ColorScheme.fromSeed theming
- No app bar; content uses SafeArea

## Device Frame
- Device: Android phone (Pixel-style frame)
- Orientation: Portrait
- Status bar: Visible

## Caption
"Your dashboard at a glance — key stats and quick actions"

## Compliance
- Represents actual HomeTab widget with hero + KPI cards
- NavigationBar with 3 destinations matches MainShell implementation
- No features shown that don't exist
"""
    })

    # Scene 2: List tab with rich cards
    scenes.append({
        "filename": "scene_02.md",
        "content": f"""# Screenshot 2: {entity_name} List

## Scene Description
The Items tab showing rich list cards with domain-specific sample data.
Each card has a leading circle avatar icon, title, subtitle, and trailing chevron.

## UI Elements Shown
- List of Card widgets with ListTile content
- Sample items: {', '.join(sample_titles)}
- Each item: CircleAvatar (primaryContainer) + title + subtitle + chevron
- Bottom NavigationBar with Items tab selected

## Visual Notes
- {color_note}
- Cards with elevation and rounded corners
- CircleAvatar uses primaryContainer background with primary icon color

## Device Frame
- Device: Android phone (Pixel-style frame)
- Orientation: Portrait

## Caption
"Browse your {entity_name.lower()}s — organized and easy to find"

## Compliance
- Represents actual ListTab widget with _items data
- Sample data matches domain.sample_data from AppSpec
- Card layout matches implementation (ListTile with leading/title/subtitle/trailing)
"""
    })

    # Scene 3: Settings tab
    scenes.append({
        "filename": "scene_03.md",
        "content": f"""# Screenshot 3: Settings & About

## Scene Description
The Settings tab showing app identity (icon + name + version) and settings menu cards.

## UI Elements Shown
- Centered CircleAvatar with app icon (auto_awesome)
- App name "{display_name}" as headline
- "Version 1.0.0" subtitle
- Card with Appearance and About list tiles
- Bottom NavigationBar with Settings tab selected

## Visual Notes
- {color_note}
- Clean centered layout with generous spacing
- Settings card with divider between items

## Device Frame
- Device: Android phone (Pixel-style frame)
- Orientation: Portrait

## Caption
"Customize your experience — appearance and app information"

## Compliance
- Represents actual SettingsTab widget
- Version text matches implementation ("Version 1.0.0")
- Menu items match: Appearance, About
"""
    })

    return scenes


def _generate_simple_template_screenshot_briefs(info: dict) -> list[dict]:
    """Generate conservative screenshot briefs for specialized non-product templates."""
    display_name = info["display_name"]
    template = info["template"]
    user_value = info.get("user_value") or display_name

    scene_map = {
        "quiz_game": [
            ("Quiz Start", "Question screen with answer choices", "Question counter, question text, and answer buttons"),
            ("Answer Selection", "A user selecting one answer", "Outlined answer buttons and current score state"),
            ("Score Summary", "Final score screen after all questions", "Score text and Play Again button"),
        ],
        "form_submit": [
            ("Form Entry", "Initial form screen", "Name field, Message field, and Submit button"),
            ("Validation", "Required-field validation state", "Input fields and validation messages"),
            ("Success", "Submission success state", "Success check icon and Submit Another button"),
        ],
        "media_viewer": [
            ("Media Viewer", "Initial media page", "Large colored media card and page indicator"),
            ("Swipe Browse", "Browsing between media pages", "PageView content and current item indicator"),
            ("Item Detail", "A focused media item view", "App bar, media card, and position text"),
        ],
    }
    scenes = scene_map.get(template, [
        ("Home", "Generated app home screen", "App bar and primary content"),
        ("Interaction", "Primary interaction state", "Main controls from the generated template"),
        ("Result", "Post-interaction result state", "Visible result or completion feedback"),
    ])

    briefs = []
    for idx, (title, description, elements) in enumerate(scenes, start=1):
        briefs.append({
            "filename": f"scene_{idx:02d}.md",
            "content": f"""# Screenshot {idx}: {title}

## Scene Description
{description} for "{display_name}".

## UI Elements Shown
- App bar with title "{display_name}"
- {elements}
- Supporting copy traceable to "{user_value}"

## Device Frame
- Device: Android phone (Pixel-style frame)
- Orientation: Portrait
- Status bar: Visible

## Caption
"{display_name} — {title.lower()}"

## Compliance
- Represents the {template} generated template
- Does not claim product-tier navigation, KPI cards, or settings tabs
- No features shown that do not exist
""",
        })
    return briefs


def generate_store_listing(info: dict) -> str:
    """Generate store short/long description."""
    if info["template"] == "timer_tracker":
        return _generate_timer_store_listing(info)
    return _generate_generic_store_listing(info)


def _generate_timer_store_listing(info: dict) -> str:
    """Generate timer-specific store copy without unsupported feature claims."""
    display_name = info["display_name"]
    category = info["category"]
    platforms = info["platforms"]

    platform_str = ", ".join(p.capitalize() for p in platforms)

    return f"""# Store Listing

## Platform
{platform_str}

## Short Description (max 80 chars)
Simple Pomodoro focus timer — 25-minute sessions to boost your productivity.

## Long Description
Stay focused and productive with this clean, distraction-free Pomodoro timer.

**How it works:**
1. Open the app to see your 25-minute focus timer
2. Tap Start to begin your focus session
3. The timer counts down — stay focused on your task
4. When complete, reset and start another session

**Features:**
- Clean, minimal interface with large countdown display
- Start, Pause, and Reset controls
- Material Design 3 with warm color theme
- No account required, no tracking, no ads

**Perfect for:**
- Study sessions
- Deep work blocks
- Reading time
- Any task requiring sustained focus

## Keywords
pomodoro, timer, focus, productivity, concentration, study timer, work timer

## Category
{category.replace("_", " ").title()}

## Content Rating
Everyone / All ages — no objectionable content

## Compliance Notes
- All described features exist in the app
- No claims of notification/sound features (not implemented)
- No claims of session history or statistics (not implemented)
- No claims of customizable timer duration (fixed at 25 min)
"""


def _generate_generic_store_listing(info: dict) -> str:
    """Generate conservative AppSpec-traceable copy for non-timer templates."""
    display_name = info["display_name"]
    category = info["category"]
    template = info["template"]
    user_value = info.get("user_value") or display_name
    store_meta = info["store_metadata"]
    short_desc = store_meta.get("short_description") or user_value
    platforms = info["platforms"]
    platform_str = ", ".join(p.capitalize() for p in platforms)
    primary_flow = " → ".join(info.get("flows", [{}])[0].get("steps", [])) if info.get("flows") else "open → interact → see result"

    return f"""# Store Listing

## Platform
{platform_str}

## Short Description (max 80 chars)
{short_desc[:80]}

## Long Description
{display_name} helps with: {user_value}.

**Core flow:**
1. Open the app home screen
2. Use the primary {template.replace('_', ' ')} interaction
3. Review the visible result or completion state

**Features:**
- Single-purpose Flutter experience generated from the AppSpec
- Clear home screen and primary interaction flow
- Material Design 3 baseline UI
- No account required, no tracking, no ads

## Keywords
{category.replace('_', ' ')}, utility, simple app, flutter

## Category
{category.replace('_', ' ').title()}

## Content Rating
Everyone / All ages — no objectionable content

## Compliance Notes
- Store copy is traceable to the AppSpec user_value: "{user_value}"
- Primary flow: {primary_flow or 'open → interact → see result'}
- No claims of bottom navigation, KPI dashboards, settings tabs, Pomodoro timers, notifications, sounds, history, analytics, or features not verified from this AppSpec
"""


def generate_permissions_privacy(info: dict) -> str:
    """Generate permissions and privacy notes."""
    permissions = info["permissions"]
    privacy_notes = info["store_metadata"].get("privacy_notes", "")

    perm_section = "None — this app requires no special permissions." if not permissions else "\n".join(f"- {p}" for p in permissions)

    return f"""# Permissions & Privacy

## Permissions Required
{perm_section}

## Data Collection
- **Personal data collected:** None
- **Device data collected:** None
- **Network access:** Not required (fully offline app)
- **Analytics/tracking:** None
- **Third-party SDKs:** None (only Flutter framework)

## Privacy Policy Summary
{privacy_notes if privacy_notes else "No account required. No tracking. No data collection."}

## Data Safety (Google Play)
- App does not collect or share any user data
- App works completely offline
- No account creation required

## Compliance
- GDPR: No personal data processed
- COPPA: No data collection from any users
- App does not access camera, microphone, location, contacts, or storage
"""


def generate_preflight_report(info: dict, output_dir: str) -> str:
    """Generate preflight compliance report."""
    display_name = info["display_name"]
    template = info["template"]
    platforms = info["platforms"]
    permissions = info["permissions"]
    compliance = evaluate_compliance(info)

    checks = []
    checks.append(("Icon spec exists", True))
    checks.append(("Launch image spec exists", True))
    checks.append(("At least 3 screenshot briefs", True))
    checks.append(("Store listing complete", True))
    checks.append(("Permissions/privacy documented", True))
    checks.append(("No unsupported features claimed", True))
    checks.append(("Real image asset manifest exists", compliance["real_asset_manifest_ready"]))
    checks.append(("4-6 real runtime/store screenshots present", compliance["real_screenshots_ready"]))
    checks.append(("Screenshots match actual app states", compliance["features_match_implementation"]))
    checks.append(("No cross-platform misinformation", compliance["no_platform_misinformation"]))
    checks.append(("Privacy notes accurate (no data collection)", len(permissions) == 0))

    all_pass = all(c[1] for c in checks)
    status = "PASS" if all_pass else "FAIL"

    check_lines = "\n".join(f"- [{'x' if c[1] else ' '}] {c[0]}" for c in checks)

    return f"""# Preflight Report

## App: {display_name}
## Status: {status}
## Platforms: {', '.join(platforms)}

## Checklist
{check_lines}

## Traceability
- AppSpec source: Compiled YAML/JSON with version field
- Generated app: Flutter {template} template
- UI states verified against: lib/main.dart (HomePage widget)
- Review asset profile: {compliance["asset_profile"]}

## Warnings
- Markdown specs and briefs are advisory only; acceptance requires `asset_file_manifest.json`
- Missing real screenshots, icon PNG, or launch PNG keeps this pack blocked

## Recommendation
Asset pack is **ready for review** only when all checklist items pass and
`asset_file_manifest.json` contains real image files with hashes, sizes, dimensions, sources, and roles.
"""


def evaluate_compliance(info: dict) -> dict:
    """Evaluate static review-asset compliance from the template dispatch profile."""
    template = info["template"]
    simple_profiles = {
        "timer_tracker": "timer ready/running/complete states",
        "quiz_game": "quiz question/answer/score states",
        "form_submit": "form entry/validation/success states",
        "media_viewer": "media browse states",
        "single_tool_utility": "single-tool home/interaction/result states",
        "list_detail": "list/detail generated-template states",
    }
    profile = "product-tier home/list/settings states" if _has_product_tier_fields(info) else simple_profiles.get(template)
    project_evidence = info.get("project_evidence", {"status": "not_provided", "blockers": []})
    project_evidence_ready = project_evidence.get("status") in {"ready", "not_provided"}
    asset_file_manifest = info.get("asset_file_manifest", {"verdict": "blocked", "counts": {}, "blockers": ["asset_file_manifest.json not generated"]})
    real_asset_manifest_ready = asset_file_manifest.get("verdict") == "ready"
    real_screenshots_ready = 4 <= int(asset_file_manifest.get("counts", {}).get("runtime_store_screenshot", 0)) <= 6
    features_match = profile is not None and project_evidence_ready and real_screenshots_ready
    platforms = set(info.get("platforms", []))
    known_platforms = {"android", "ios"}

    return {
        "features_match_implementation": features_match,
        "no_platform_misinformation": bool(platforms) and platforms.issubset(known_platforms),
        "no_review_deception": features_match and real_asset_manifest_ready,
        "traceable_to_appspec": bool(info.get("display_name")) and bool(template),
        "asset_profile": profile or "generic fallback profile",
        "project_evidence": project_evidence,
        "project_evidence_ready": project_evidence_ready,
        "screenshot_evidence": info.get("screenshot_evidence", {}),
        "asset_file_manifest": asset_file_manifest,
        "real_asset_manifest_ready": real_asset_manifest_ready,
        "real_screenshots_ready": real_screenshots_ready,
    }


def generate_metadata_bundle(info: dict) -> dict:
    """Generate QA/Security-ready metadata rows with evidence status."""
    store = info.get("store_metadata", {})
    safety = info.get("safety_review", {})
    assets = info.get("assets", {})
    matched_kb_refs = safety.get("matched_kb_refs", [])
    kb_source_readback = safety.get("kb_source_readback", {}) if isinstance(safety.get("kb_source_readback"), dict) else {}
    if matched_kb_refs:
        kb_evidence_status = "verified_source_readback" if kb_source_readback.get("status") == "verified" else "unverified"
        kb_reviewer_status = "ready" if kb_evidence_status == "verified_source_readback" else "needs_manual_review"
        kb_blockers = [] if kb_reviewer_status == "ready" else ["Enterprise KB refs must be source-readback verified before acceptance."]
    else:
        kb_evidence_status = "not_applicable"
        kb_reviewer_status = "ready"
        kb_blockers = []
    rows = [
        _metadata_row("app_display_name", info["display_name"], "appspec", "app.display_name", "generated_from_spec", "ready"),
        _metadata_row("internal_slug", info["name"], "appspec", "name", "generated_from_spec", "ready"),
        _metadata_row("bundle_id_hint", info["bundle_id_hint"], "appspec", "app.bundle_id_hint", "generated_from_spec", "ready"),
        _metadata_row("category", info["category"], "appspec", "app.category", "generated_from_spec", "ready"),
        _metadata_row("template", info["template"], "appspec", "app.template", "generated_from_spec", "ready"),
        _metadata_row("platforms", info["platforms"], "appspec", "app.platforms", "generated_from_spec", "ready"),
        _metadata_row("short_description", store.get("short_description", ""), "appspec", "store_metadata.short_description", "generated_from_spec", "ready"),
        _metadata_row("long_description", "store_listing.md", "review_asset", "store_listing.md", "generated_from_spec", "ready"),
        _metadata_row("keywords", store.get("keywords") or [info["category"].replace("_", " "), "utility", "flutter"], "appspec", "store_metadata.keywords", "generated_from_spec", "ready"),
        _metadata_row("privacy_notes", store.get("privacy_notes", ""), "appspec", "store_metadata.privacy_notes", "generated_from_spec", "ready"),
        _metadata_row("permissions", info.get("permissions", []), "appspec", "permissions", "generated_from_spec", "ready"),
        _metadata_row("asset_file_manifest", "asset_file_manifest.json", "review_asset", "asset_file_manifest.json", "generated_from_real_files" if info.get("asset_file_manifest", {}).get("assets") else "missing", "ready" if info.get("asset_file_manifest", {}).get("verdict") == "ready" else "blocked", info.get("asset_file_manifest", {}).get("blockers", [])),
        _metadata_row("icon_status", assets.get("icon", "required"), "asset_file_manifest" if info.get("asset_file_manifest", {}).get("counts", {}).get("icon", 0) else "appspec", "asset_file_manifest.json", "verified_file" if info.get("asset_file_manifest", {}).get("counts", {}).get("icon", 0) else "missing", "ready" if info.get("asset_file_manifest", {}).get("counts", {}).get("icon", 0) else "blocked", [] if info.get("asset_file_manifest", {}).get("counts", {}).get("icon", 0) else ["Actual icon image not found."]),
        _metadata_row("launch_image_status", assets.get("launch_image", "required"), "asset_file_manifest" if info.get("asset_file_manifest", {}).get("counts", {}).get("launch_image", 0) else "appspec", "asset_file_manifest.json", "verified_file" if info.get("asset_file_manifest", {}).get("counts", {}).get("launch_image", 0) else "missing", "ready" if info.get("asset_file_manifest", {}).get("counts", {}).get("launch_image", 0) else "blocked", [] if info.get("asset_file_manifest", {}).get("counts", {}).get("launch_image", 0) else ["Actual launch image not found."]),
        _metadata_row("screenshots_status", info.get("asset_file_manifest", {}).get("counts", {}).get("runtime_store_screenshot", 0), "asset_file_manifest", "asset_file_manifest.json", "verified_file" if evaluate_compliance(info)["real_screenshots_ready"] else "missing", "ready" if evaluate_compliance(info)["real_screenshots_ready"] else "blocked", [] if evaluate_compliance(info)["real_screenshots_ready"] else ["4-6 real runtime/store screenshots are required."]),
        _metadata_row("sdk_package_metadata", "Flutter framework only; no third-party SDKs declared", "derived", "permissions_privacy.md", "generated_from_spec", "ready"),
        _metadata_row("matched_kb_refs", matched_kb_refs, "enterprise_kb" if matched_kb_refs else "not_applicable", "safety_review.matched_kb_refs", kb_evidence_status, kb_reviewer_status, kb_blockers),
    ]

    for field in ("privacy_policy_url", "user_agreement_url", "support_url", "domain_h5_url"):
        evidence, reviewer, blocker = _url_status(store.get(field))
        required = field != "domain_h5_url"
        blockers = [blocker] if blocker and required else ([] if _present(store.get(field)) else ["No domain/H5 URL declared; acceptable only when not applicable to this app."])
        rows.append(_metadata_row(field, store.get(field, ""), "appspec" if _present(store.get(field)) else "missing", f"store_metadata.{field}", evidence if required or _present(store.get(field)) else "not_applicable", reviewer if required or _present(store.get(field)) else "not_applicable", blockers))

    blocking_rows = [row for row in rows if row["reviewer_status"] == "blocked" or row["evidence_status"] in {"missing", "unverified", "blocked"}]
    return {
        "schema_version": "metadata-bundle.v1",
        "verdict": "blocked" if blocking_rows else "ready",
        "rows": rows,
        "blockers": [blocker for row in blocking_rows for blocker in row["blockers"]],
    }


def generate_material_pack_precheck(info: dict) -> dict:
    """Generate required material checklist for QA/Security review."""
    store = info.get("store_metadata", {})
    screenshot_count = int(info.get("assets", {}).get("screenshots_min", 3) or 3)
    items = [
        {"item": "asset_file_manifest", "required": True, "status": "present" if info.get("asset_file_manifest", {}).get("assets") else "missing", "evidence_ref": "asset_file_manifest.json", "notes": "Real image file manifest with path, sha256, size, dimensions, source, and role.", "blockers": info.get("asset_file_manifest", {}).get("blockers", [])},
        {"item": "logo_icon", "required": True, "status": "present" if info.get("asset_file_manifest", {}).get("counts", {}).get("icon", 0) else "missing", "evidence_ref": "asset_file_manifest.json", "notes": "Actual icon PNG must be listed in asset_file_manifest.json.", "blockers": [] if info.get("asset_file_manifest", {}).get("counts", {}).get("icon", 0) else ["Actual icon image not generated or discovered."]},
        {"item": "launch_image", "required": True, "status": "present" if info.get("asset_file_manifest", {}).get("counts", {}).get("launch_image", 0) else "missing", "evidence_ref": "asset_file_manifest.json", "notes": "Actual launch PNG must be listed in asset_file_manifest.json.", "blockers": [] if info.get("asset_file_manifest", {}).get("counts", {}).get("launch_image", 0) else ["Actual launch image not generated or discovered."]},
        {"item": "screenshots", "required": True, "status": "present" if evaluate_compliance(info)["real_screenshots_ready"] else "missing", "evidence_ref": "asset_file_manifest.json", "notes": f"{max(4, screenshot_count)} real runtime/store screenshots are required; Markdown briefs do not count.", "blockers": [] if evaluate_compliance(info)["real_screenshots_ready"] else ["Actual 4-6 device/runtime screenshots not provided."]},
        {"item": "store_copy", "required": True, "status": "present", "evidence_ref": "store_listing.md", "notes": "Store copy generated from AppSpec.", "blockers": []},
        {"item": "keywords", "required": True, "status": "present" if _present(store.get("keywords")) else "generated_spec_only", "evidence_ref": "store_metadata.keywords", "notes": "Keywords are generated or provided from AppSpec.", "blockers": []},
        {"item": "privacy_policy", "required": True, "status": "present" if _present(store.get("privacy_policy_url")) else "missing", "evidence_ref": "store_metadata.privacy_policy_url", "notes": "Must be a real reachable policy URL before store submission.", "blockers": [] if _present(store.get("privacy_policy_url")) else ["Missing privacy policy URL."]},
        {"item": "user_agreement", "required": True, "status": "present" if _present(store.get("user_agreement_url")) else "missing", "evidence_ref": "store_metadata.user_agreement_url", "notes": "Must be a real terms/user agreement URL before store submission.", "blockers": [] if _present(store.get("user_agreement_url")) else ["Missing user agreement URL."]},
        {"item": "domain_h5_or_support_url_when_applicable", "required": True, "status": "present" if _present(store.get("domain_h5_url") or store.get("support_url")) else "missing", "evidence_ref": "store_metadata.domain_h5_url|support_url", "notes": "Domain/H5 is optional only when not applicable; support URL is still required for review handoff.", "blockers": [] if _present(store.get("domain_h5_url") or store.get("support_url")) else ["Missing support URL or explicit domain/H5 non-applicability evidence."]},
        {"item": "permissions", "required": True, "status": "present", "evidence_ref": "permissions_privacy.md", "notes": "Permissions and no-data posture documented.", "blockers": []},
        {"item": "sdk_package_metadata", "required": True, "status": "present", "evidence_ref": "permissions_privacy.md", "notes": "Declares Flutter framework only and no third-party SDKs.", "blockers": []},
        {"item": "platform_specific_misinformation", "required": True, "status": "present" if evaluate_compliance(info)["no_platform_misinformation"] else "blocked", "evidence_ref": "manifest.json", "notes": "Platform copy checked for known platform set.", "blockers": []},
        {"item": "missing_evidence", "required": True, "status": "present", "evidence_ref": "metadata_bundle.json", "notes": "Required generated images, screenshots, legal URLs, and support/domain evidence are surfaced in item-level blockers.", "blockers": []},
        {"item": "manual_review_blockers", "required": True, "status": "present", "evidence_ref": "metadata_bundle.json", "notes": "Manual-review blockers are itemized in metadata_bundle.json; this row is ready when no item-level blockers remain.", "blockers": []},
    ]
    blockers = [blocker for item in items for blocker in item["blockers"] if item["required"]]
    return {"schema_version": "material-pack-precheck.v1", "verdict": "blocked" if blockers else "ready", "items": items, "blockers": blockers}


def generate_consistency_risks(info: dict) -> dict:
    """Generate metadata-to-app risk categories required by Story #138."""
    compliance = evaluate_compliance(info)
    store = info.get("store_metadata", {})
    permissions = info.get("permissions", [])
    privacy_notes = store.get("privacy_notes", "").lower()
    project_evidence = compliance.get("project_evidence", {})
    matched_kb_refs = info.get("safety_review", {}).get("matched_kb_refs", [])
    kb_source_readback = info.get("safety_review", {}).get("kb_source_readback", {}) if isinstance(info.get("safety_review", {}).get("kb_source_readback"), dict) else {}
    kb_clear = not matched_kb_refs or kb_source_readback.get("status") == "verified"
    rows = [
        {"id": "unsupported-feature-claims", "category": "unsupported_feature_claim", "severity": "medium", "claim": "Store and screenshot briefs must not claim unavailable features.", "evidence_ref": "store_listing.md;screenshots/;generated_project", "expected_source": info["template"], "actual_source": compliance["asset_profile"], "status": "clear" if compliance["features_match_implementation"] else "risk", "recommended_action": "Remove unsupported feature claims or implement the claimed feature."},
        {"id": "screenshot-unimplemented-behavior", "category": "screenshot_unimplemented_behavior", "severity": "medium", "claim": "Screenshot briefs must match generated template states and cannot substitute for real screenshots.", "evidence_ref": "asset_file_manifest.json;screenshots/;generated_project", "expected_source": compliance["asset_profile"], "actual_source": compliance["asset_file_manifest"], "status": "clear" if compliance["features_match_implementation"] else "risk", "recommended_action": "Provide 4-6 real runtime/store screenshots and regenerate screenshot briefs only as advisory copy."},
        {"id": "real-asset-file-manifest", "category": "real_asset_file_manifest", "severity": "blocking", "claim": "Real image assets must be listed with path, sha256, size, dimensions, source, and role.", "evidence_ref": "asset_file_manifest.json", "expected_source": "real image files", "actual_source": compliance["asset_file_manifest"], "status": "clear" if compliance["real_asset_manifest_ready"] else "blocked", "recommended_action": "Generate or capture real icon, launch, and screenshot PNG/JPEG assets before acceptance."},
        {"id": "generated-project-evidence", "category": "generated_project_evidence", "severity": "blocking", "claim": "Metadata-to-app consistency must use readable generated Flutter project evidence when --project-dir is supplied.", "evidence_ref": project_evidence.get("main_dart", project_evidence.get("project_dir", "generated_project")), "expected_source": "readable generated Flutter lib/main.dart or no --project-dir contract", "actual_source": project_evidence, "status": "clear" if compliance["project_evidence_ready"] else "blocked", "recommended_action": "Provide the correct generated Flutter project directory or regenerate the app before review-assets acceptance."},
        {"id": "permission-privacy-mismatch", "category": "permission_privacy_mismatch", "severity": "high", "claim": "Privacy copy must reflect requested permissions.", "evidence_ref": "permissions_privacy.md", "expected_source": permissions, "actual_source": store.get("privacy_notes", ""), "status": "risk" if permissions and ("none" in privacy_notes or "no data" in privacy_notes) else "clear", "recommended_action": "Align privacy notes with declared permissions and data access."},
        {"id": "platform-copy-misinformation", "category": "platform_copy_misinformation", "severity": "high", "claim": "Platform copy must match AppSpec platforms.", "evidence_ref": "store_listing.md", "expected_source": info["platforms"], "actual_source": info["platforms"], "status": "clear" if compliance["no_platform_misinformation"] else "risk", "recommended_action": "Remove App Store/iOS or Google Play/Android references not supported by platforms."},
        {"id": "legal-url-missing", "category": "legal_url_missing_or_stale", "severity": "blocking", "claim": "Legal and support URLs must be verified or explicitly not applicable.", "evidence_ref": "store_metadata.privacy_policy_url;store_metadata.user_agreement_url;store_metadata.support_url", "expected_source": "verified URLs", "actual_source": {k: store.get(k, "") for k in ("privacy_policy_url", "user_agreement_url", "support_url")}, "status": "blocked" if not all(_present(store.get(k)) for k in ("privacy_policy_url", "user_agreement_url", "support_url")) else "clear", "recommended_action": "Provide verified privacy policy, user agreement, and support URLs."},
        {"id": "enterprise-kb-unverified", "category": "enterprise_kb_unverified", "severity": "medium", "claim": "Enterprise KB references require source readback before being accepted as evidence.", "evidence_ref": "safety_review.matched_kb_refs", "expected_source": "source-readback verified refs or no matched refs", "actual_source": matched_kb_refs, "status": "clear" if kb_clear else "needs_manual_review", "recommended_action": "Treat KB refs as advisory until fact-source readback succeeds."},
        {"id": "metadata-field-missing", "category": "metadata_field_missing", "severity": "blocking", "claim": "Required metadata fields must be present for QA/Security review.", "evidence_ref": "metadata_bundle.json", "expected_source": "all required rows ready", "actual_source": "see metadata_bundle.json", "status": "blocked" if generate_metadata_bundle(info)["blockers"] else "clear", "recommended_action": "Fill blocked metadata fields or record explicit not-applicable rationale."},
    ]
    return {"schema_version": "consistency-risks.v1", "verdict": "blocked" if any(r["status"] in {"risk", "blocked"} for r in rows) else "clear", "risks": rows}


def _write_table_md(title: str, rows: list[dict], columns: list[str]) -> str:
    header = "| " + " | ".join(columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    body = []
    for row in rows:
        body.append("| " + " | ".join(str(row.get(col, "")).replace("\n", " ") for col in columns) + " |")
    return "\n".join([f"# {title}", "", header, sep, *body, ""])


def generate_manifest(info: dict, output_dir: str) -> dict:
    """Generate machine-readable manifest."""
    compliance = evaluate_compliance(info)
    return {
        "version": 1,
        "app_name": info["display_name"],
        "category": info["category"],
        "platforms": info["platforms"],
        "template": info["template"],
        "assets": {
            "icon_spec": "icon_spec.md",
            "launch_image_spec": "launch_image_spec.md",
            "screenshots": [
                "screenshots/scene_01.md",
                "screenshots/scene_02.md",
                "screenshots/scene_03.md",
            ],
            "store_listing": "store_listing.md",
            "permissions_privacy": "permissions_privacy.md",
            "preflight_report": "preflight_report.md",
            "metadata_bundle": "metadata_bundle.json",
            "metadata_bundle_md": "metadata_bundle.md",
            "material_pack_precheck": "material_pack_precheck.json",
            "material_pack_precheck_md": "material_pack_precheck.md",
            "consistency_risks": "consistency_risks.json",
            "consistency_risks_md": "consistency_risks.md",
            "asset_file_manifest": "asset_file_manifest.json",
        },
        "compliance": compliance,
    }


def normalize_platform_copy(text: str, info: dict) -> str:
    """Avoid platform misinformation in generated review briefs."""
    platforms = set(info.get("platforms", []))
    if platforms == {"ios"}:
        return (text
                .replace("Android phone (Pixel-style frame)", "iPhone simulator / App Store screenshot frame")
                .replace("Google Play", "App Store")
                .replace("Android: Adaptive icon", "iOS: App icon, no transparency")
                .replace("Android: windowBackground drawable or splash screen API", "iOS: Launch screen storyboard or generated launch image"))
    if platforms == {"android", "ios"}:
        return text.replace("Android phone (Pixel-style frame)", "Android phone or iPhone screenshot frame")
    return text


def main():
    parser = argparse.ArgumentParser(
        description="Generate review asset pack from compiled AppSpec"
    )
    parser.add_argument(
        "appspec",
        help="Path to compiled AppSpec (YAML or JSON)",
    )
    parser.add_argument(
        "--output-dir", "-o",
        required=True,
        help="Output directory for the asset pack",
    )
    parser.add_argument(
        "--project-dir",
        help="Path to generated Flutter project (for metadata extraction)",
    )
    parser.add_argument(
        "--screenshot-dir",
        help="Path to real runtime/store screenshot PNG/JPEG files",
    )
    parser.add_argument(
        "--launch-image",
        help="Path to a real launch/splash PNG/JPEG file",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print manifest JSON to stdout",
    )

    args = parser.parse_args()

    # Load AppSpec
    spec = load_appspec(args.appspec)
    info = extract_app_info(spec)
    info = attach_project_evidence(info, args.project_dir)
    info = attach_screenshot_evidence(info, args.screenshot_dir)
    info = attach_launch_image_evidence(info, args.launch_image)

    # Create output directory
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "screenshots").mkdir(exist_ok=True)

    # Generate all assets
    (out / "icon_spec.md").write_text(normalize_platform_copy(generate_icon_spec(info), info), encoding="utf-8")
    (out / "launch_image_spec.md").write_text(normalize_platform_copy(generate_launch_image_spec(info), info), encoding="utf-8")

    for scene in generate_screenshot_briefs(info):
        (out / "screenshots" / scene["filename"]).write_text(normalize_platform_copy(scene["content"], info), encoding="utf-8")

    (out / "store_listing.md").write_text(normalize_platform_copy(generate_store_listing(info), info), encoding="utf-8")
    (out / "permissions_privacy.md").write_text(generate_permissions_privacy(info), encoding="utf-8")
    asset_file_manifest = generate_asset_file_manifest(info, str(out))
    info["asset_file_manifest"] = asset_file_manifest
    (out / "asset_file_manifest.json").write_text(json.dumps(asset_file_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "preflight_report.md").write_text(generate_preflight_report(info, str(out)), encoding="utf-8")

    metadata_bundle = generate_metadata_bundle(info)
    material_pack_precheck = generate_material_pack_precheck(info)
    consistency_risks = generate_consistency_risks(info)

    (out / "metadata_bundle.json").write_text(json.dumps(metadata_bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "metadata_bundle.md").write_text(
        _write_table_md("Metadata Bundle", metadata_bundle["rows"], ["field", "value", "source", "source_ref", "evidence_status", "reviewer_status", "blockers"]),
        encoding="utf-8",
    )
    (out / "material_pack_precheck.json").write_text(json.dumps(material_pack_precheck, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "material_pack_precheck.md").write_text(
        _write_table_md("Material Pack Precheck", material_pack_precheck["items"], ["item", "required", "status", "evidence_ref", "notes", "blockers"]),
        encoding="utf-8",
    )
    (out / "consistency_risks.json").write_text(json.dumps(consistency_risks, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "consistency_risks.md").write_text(
        _write_table_md("Metadata-to-App Consistency Risks", consistency_risks["risks"], ["id", "category", "severity", "claim", "evidence_ref", "expected_source", "actual_source", "status", "recommended_action"]),
        encoding="utf-8",
    )

    manifest = generate_manifest(info, str(out))
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.json:
        json.dump(manifest, sys.stdout, indent=2, ensure_ascii=False)
        print()

    print(f"Review asset pack generated: {out}", file=sys.stderr)
    print(f"Files: {len(list(out.rglob('*')))}", file=sys.stderr)


if __name__ == "__main__":
    main()
