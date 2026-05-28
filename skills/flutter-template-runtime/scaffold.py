#!/usr/bin/env python3
"""Flutter Template Runtime - Scaffold CLI.

Consumes a validated AppSpec YAML/JSON and generates a Flutter project directory
using governed A-package templates.

Usage:
    python scaffold.py <appspec_path> [--output-dir <dir>]
"""

import argparse
import json
import os
import sys
from pathlib import Path

import yaml


def load_appspec(path: str) -> dict:
    """Load and return AppSpec from YAML or JSON file."""
    p = Path(path)
    if not p.exists():
        print(f"Error: AppSpec file not found: {path}", file=sys.stderr)
        sys.exit(1)

    content = p.read_text(encoding="utf-8")
    if p.suffix in (".yaml", ".yml"):
        return yaml.safe_load(content)
    elif p.suffix == ".json":
        return json.loads(content)
    else:
        # Try YAML first, then JSON
        try:
            return yaml.safe_load(content)
        except Exception:
            return json.loads(content)


def sanitize_package_name(name: str, appspec: dict = None) -> str:
    """Convert display name to a valid Dart package name."""
    import re
    # Replace non-ascii and non-alphanumeric with underscore
    sanitized = re.sub(r'[^a-z0-9_]', '_', name.lower())
    sanitized = re.sub(r'_+', '_', sanitized)
    sanitized = sanitized.strip('_')
    # If the name was mostly non-ascii (e.g. Chinese), derive from template+category
    if not sanitized or len(sanitized) < 3:
        if appspec:
            template = appspec["app"].get("template", "utility")
            category = appspec["app"].get("category", "app")
            sanitized = f"{category}_{template}"
        else:
            sanitized = "flutter_app"
    if not sanitized[0].isalpha():
        sanitized = 'app_' + sanitized
    return sanitized


def derive_bundle_id(hint: str, package_name: str) -> str:
    """Derive a valid bundle ID from hint or package name."""
    import re
    if hint and re.match(r'^[a-z][a-z0-9]*(\.[a-z][a-z0-9]*)+$', hint):
        return hint
    return f"com.example.{package_name}"


def generate_project(appspec: dict, output_dir: str) -> str:
    """Generate Flutter project from AppSpec. Returns project path."""
    display_name = appspec["app"]["display_name"]
    package_name = sanitize_package_name(display_name, appspec)
    bundle_id = derive_bundle_id(appspec["app"].get("bundle_id_hint", ""), package_name)
    template = appspec["app"].get("template", "single_tool_utility")
    category = appspec["app"].get("category", "utility")
    pages = appspec.get("pages", [])
    user_value = appspec.get("user_value", display_name)

    project_dir = Path(output_dir) / package_name
    project_dir.mkdir(parents=True, exist_ok=True)

    # Determine template generator
    if template in ("single_tool_utility", "timer_tracker"):
        _generate_single_tool_utility(
            project_dir=project_dir,
            package_name=package_name,
            display_name=display_name,
            bundle_id=bundle_id,
            category=category,
            pages=pages,
            user_value=user_value,
            appspec=appspec,
        )
    else:
        # Fallback to single_tool_utility for now
        _generate_single_tool_utility(
            project_dir=project_dir,
            package_name=package_name,
            display_name=display_name,
            bundle_id=bundle_id,
            category=category,
            pages=pages,
            user_value=user_value,
            appspec=appspec,
        )

    print(f"Generated Flutter project: {project_dir}")
    return str(project_dir)


def _generate_single_tool_utility(
    project_dir: Path,
    package_name: str,
    display_name: str,
    bundle_id: str,
    category: str,
    pages: list,
    user_value: str,
    appspec: dict,
):
    """Generate a single-tool utility Flutter app (includes timer/tracker)."""
    lib_dir = project_dir / "lib"
    lib_dir.mkdir(exist_ok=True)
    test_dir = project_dir / "test"
    test_dir.mkdir(exist_ok=True)
    android_dir = project_dir / "android" / "app" / "src" / "main"
    android_dir.mkdir(parents=True, exist_ok=True)

    # Determine if this is a timer app
    is_timer = _is_timer_app(appspec)

    # Generate pubspec.yaml
    _write_pubspec(project_dir, package_name, display_name)

    # Generate analysis_options.yaml
    _write_analysis_options(project_dir)

    # Generate lib/main.dart
    if is_timer:
        _write_timer_main_dart(lib_dir, display_name, user_value)
    else:
        _write_basic_main_dart(lib_dir, display_name, user_value, pages)

    # Generate test/widget_test.dart
    _write_widget_test(test_dir, package_name, is_timer)

    # Generate AndroidManifest.xml (minimal, no extra permissions)
    _write_android_manifest(android_dir, bundle_id, display_name)


def _is_timer_app(appspec: dict) -> bool:
    """Detect if this is a timer/countdown app."""
    template = appspec["app"].get("template", "")
    if template == "timer_tracker":
        return True
    name = appspec.get("name", "").lower()
    user_value = appspec.get("user_value", "").lower()
    keywords = ["timer", "countdown", "pomodoro", "番茄钟", "计时", "专注"]
    return any(k in name or k in user_value for k in keywords)


def _write_pubspec(project_dir: Path, package_name: str, display_name: str):
    content = f"""name: {package_name}
description: {display_name}
publish_to: 'none'
version: 1.0.0+1

environment:
  sdk: '>=3.0.0 <4.0.0'

dependencies:
  flutter:
    sdk: flutter

dev_dependencies:
  flutter_test:
    sdk: flutter
  flutter_lints: ^5.0.0

flutter:
  uses-material-design: true
"""
    (project_dir / "pubspec.yaml").write_text(content, encoding="utf-8")


def _write_analysis_options(project_dir: Path):
    content = """include: package:flutter_lints/flutter.yaml

linter:
  rules:
    prefer_const_constructors: true
    prefer_const_declarations: true
"""
    (project_dir / "analysis_options.yaml").write_text(content, encoding="utf-8")


def _write_timer_main_dart(lib_dir: Path, display_name: str, user_value: str):
    """Generate a focus timer app with start/pause/reset."""
    content = f'''import 'dart:async';
import 'package:flutter/material.dart';

void main() {{
  runApp(const FocusTimerApp());
}}

class FocusTimerApp extends StatelessWidget {{
  const FocusTimerApp({{super.key}});

  @override
  Widget build(BuildContext context) {{
    return MaterialApp(
      title: '{display_name}',
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: Colors.deepOrange),
        useMaterial3: true,
      ),
      home: const HomePage(),
      debugShowCheckedModeBanner: false,
    );
  }}
}}

class HomePage extends StatefulWidget {{
  const HomePage({{super.key}});

  @override
  State<HomePage> createState() => _HomePageState();
}}

class _HomePageState extends State<HomePage> {{
  static const int _defaultDuration = 25 * 60; // 25 minutes
  int _remainingSeconds = _defaultDuration;
  bool _isRunning = false;
  Timer? _timer;

  String get _formattedTime {{
    final minutes = _remainingSeconds ~/ 60;
    final seconds = _remainingSeconds % 60;
    return '${{minutes.toString().padLeft(2, '0')}}:${{seconds.toString().padLeft(2, '0')}}';
  }}

  void _startTimer() {{
    if (_remainingSeconds <= 0) return;
    setState(() => _isRunning = true);
    _timer = Timer.periodic(const Duration(seconds: 1), (timer) {{
      setState(() {{
        if (_remainingSeconds > 0) {{
          _remainingSeconds--;
        }} else {{
          _timer?.cancel();
          _isRunning = false;
        }}
      }});
    }});
  }}

  void _pauseTimer() {{
    _timer?.cancel();
    setState(() => _isRunning = false);
  }}

  void _resetTimer() {{
    _timer?.cancel();
    setState(() {{
      _remainingSeconds = _defaultDuration;
      _isRunning = false;
    }});
  }}

  @override
  void dispose() {{
    _timer?.cancel();
    super.dispose();
  }}

  @override
  Widget build(BuildContext context) {{
    return Scaffold(
      appBar: AppBar(
        title: const Text('{display_name}'),
        backgroundColor: Theme.of(context).colorScheme.inversePrimary,
      ),
      body: Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Text(
              '{user_value}',
              style: Theme.of(context).textTheme.titleMedium,
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 48),
            Text(
              _formattedTime,
              style: Theme.of(context).textTheme.displayLarge?.copyWith(
                fontWeight: FontWeight.bold,
                fontFamily: 'monospace',
              ),
            ),
            const SizedBox(height: 48),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                if (!_isRunning)
                  FilledButton.icon(
                    onPressed: _startTimer,
                    icon: const Icon(Icons.play_arrow),
                    label: const Text('Start'),
                  )
                else
                  FilledButton.icon(
                    onPressed: _pauseTimer,
                    icon: const Icon(Icons.pause),
                    label: const Text('Pause'),
                  ),
                const SizedBox(width: 16),
                OutlinedButton.icon(
                  onPressed: _resetTimer,
                  icon: const Icon(Icons.refresh),
                  label: const Text('Reset'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }}
}}
'''
    (lib_dir / "main.dart").write_text(content, encoding="utf-8")


def _write_basic_main_dart(lib_dir: Path, display_name: str, user_value: str, pages: list):
    """Generate a basic single-page utility app."""
    home_title = pages[0]["title"] if pages else display_name
    home_purpose = pages[0].get("purpose", user_value) if pages else user_value

    content = f'''import 'package:flutter/material.dart';

void main() {{
  runApp(const MyApp());
}}

class MyApp extends StatelessWidget {{
  const MyApp({{super.key}});

  @override
  Widget build(BuildContext context) {{
    return MaterialApp(
      title: '{display_name}',
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: Colors.blue),
        useMaterial3: true,
      ),
      home: const HomePage(),
      debugShowCheckedModeBanner: false,
    );
  }}
}}

class HomePage extends StatelessWidget {{
  const HomePage({{super.key}});

  @override
  Widget build(BuildContext context) {{
    return Scaffold(
      appBar: AppBar(
        title: const Text('{home_title}'),
        backgroundColor: Theme.of(context).colorScheme.inversePrimary,
      ),
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24.0),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                Icons.build,
                size: 64,
                color: Theme.of(context).colorScheme.primary,
              ),
              const SizedBox(height: 24),
              Text(
                '{home_purpose}',
                style: Theme.of(context).textTheme.headlineSmall,
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 16),
              Text(
                '{user_value}',
                style: Theme.of(context).textTheme.bodyLarge,
                textAlign: TextAlign.center,
              ),
            ],
          ),
        ),
      ),
    );
  }}
}}
'''
    (lib_dir / "main.dart").write_text(content, encoding="utf-8")


def _write_widget_test(test_dir: Path, package_name: str, is_timer: bool = True):
    app_class = "FocusTimerApp" if is_timer else "MyApp"
    content = f"""import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:{package_name}/main.dart';

void main() {{
  testWidgets('App renders without crashing', (WidgetTester tester) async {{
    await tester.pumpWidget(const {app_class}());
    expect(find.byType(MaterialApp), findsOneWidget);
  }});
}}
"""
    (test_dir / "widget_test.dart").write_text(content, encoding="utf-8")


def _write_android_manifest(android_dir: Path, bundle_id: str, display_name: str):
    content = f"""<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="{bundle_id}">
    <application
        android:label="{display_name}"
        android:icon="@mipmap/ic_launcher">
        <activity
            android:name=".MainActivity"
            android:exported="true"
            android:launchMode="singleTop"
            android:theme="@style/LaunchTheme">
            <intent-filter>
                <action android:name="android.intent.action.MAIN"/>
                <category android:name="android.intent.category.LAUNCHER"/>
            </intent-filter>
        </activity>
    </application>
</manifest>
"""
    (android_dir / "AndroidManifest.xml").write_text(content, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(
        description="Flutter Template Runtime - generate Flutter project from AppSpec"
    )
    parser.add_argument("appspec", help="Path to validated AppSpec YAML/JSON file")
    parser.add_argument(
        "--output-dir", "-o",
        default=".",
        help="Output directory for generated project (default: current directory)",
    )
    args = parser.parse_args()

    appspec = load_appspec(args.appspec)
    project_path = generate_project(appspec, args.output_dir)
    print(f"Done. Project at: {project_path}")


if __name__ == "__main__":
    main()
