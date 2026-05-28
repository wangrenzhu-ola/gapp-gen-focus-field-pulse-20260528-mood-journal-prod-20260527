#!/usr/bin/env python3
from __future__ import annotations
"""
flutter-template-runtime: Generate a runnable Flutter MVP from a validated AppSpec.

Usage:
    python generate.py <appspec_path> [--output-dir PATH] [--flutter PATH]

Reads AppSpec YAML/JSON, runs `flutter create`, then overwrites with template-driven
source code matching the AppSpec's template type, pages, and flows.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import yaml


def load_appspec(path: str) -> dict:
    """Load AppSpec from YAML or JSON file."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix in (".yaml", ".yml"):
        return yaml.safe_load(text)
    return json.loads(text)


def slugify_dart(name: str) -> str:
    """Convert name to valid Dart/Flutter project name (lowercase, underscores, ascii)."""
    import re
    ascii_name = re.sub(r"[^a-z0-9_]", "", name.lower().replace(" ", "_").replace("-", "_"))
    # Must start with letter
    ascii_name = re.sub(r"^[^a-z]+", "", ascii_name)
    return ascii_name[:30] or "flutter_app"


def run_flutter_create(flutter_bin: str, project_name: str, output_dir: Path, platforms: list[str] | None = None) -> Path:
    """Scaffold a Flutter project using flutter create."""
    project_dir = output_dir / project_name
    if project_dir.exists():
        shutil.rmtree(project_dir)

    selected_platforms = platforms or ["android"]
    cmd = [
        flutter_bin, "create",
        "--project-name", project_name,
        "--org", "com.example",
        "--platforms", ",".join(selected_platforms),
        str(project_dir),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise RuntimeError(f"flutter create failed:\n{result.stderr}\n{result.stdout}")
    return project_dir


def _generate_widget_test(appspec: dict, project_name: str) -> str:
    """Generate a smoke test that matches the generated app instead of Flutter's counter app."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    template = appspec["app"]["template"]

    extra_assertions = []
    if template == "timer_tracker":
        extra_assertions = [
            "expect(find.text('25:00'), findsOneWidget);",
            "expect(find.text('Start'), findsOneWidget);",
            "expect(find.text('Reset'), findsOneWidget);",
            "expect(find.byIcon(Icons.add), findsNothing);",
        ]
    assertion_block = "\n".join(f"            {line}" for line in extra_assertions)

    return dedent(f"""\
        import 'package:flutter/material.dart';
        import 'package:flutter_test/flutter_test.dart';

        import 'package:{project_name}/main.dart';

        void main() {{
          testWidgets('generated app renders home screen', (WidgetTester tester) async {{
            await tester.pumpWidget(const MyApp());
            await tester.pump();

            expect(find.byType(MaterialApp), findsOneWidget);
            expect(find.text('{display_name}'), findsWidgets);
{assertion_block}
          }});
        }}
    """)


# --- Template generators ---

def generate_timer_tracker(appspec: dict) -> str:
    """Generate main.dart for timer/tracker template."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    user_value = _escape_dart_string(appspec.get("user_value", appspec["app"]["display_name"]))
    return dedent(f'''\
        import 'package:flutter/material.dart';
        import 'dart:async';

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
                colorScheme: ColorScheme.fromSeed(seedColor: Colors.deepPurple),
                useMaterial3: true,
              ),
              home: const HomePage(),
            );
          }}
        }}

        class HomePage extends StatefulWidget {{
          const HomePage({{super.key}});

          @override
          State<HomePage> createState() => _HomePageState();
        }}

        class _HomePageState extends State<HomePage> {{
          static const int _defaultDuration = 25 * 60;
          int _remainingSeconds = _defaultDuration;
          bool _isRunning = false;
          Timer? _timer;

          String get _timeDisplay {{
            final minutes = _remainingSeconds ~/ 60;
            final seconds = _remainingSeconds % 60;
            return '${{minutes.toString().padLeft(2, '0')}}:${{seconds.toString().padLeft(2, '0')}}';
          }}

          void _startTimer() {{
            if (_isRunning) return;
            setState(() => _isRunning = true);
            _timer = Timer.periodic(const Duration(seconds: 1), (timer) {{
              if (_remainingSeconds <= 0) {{
                _pauseTimer();
                _showComplete();
              }} else {{
                setState(() => _remainingSeconds--);
              }}
            }});
          }}

          void _pauseTimer() {{
            _timer?.cancel();
            setState(() => _isRunning = false);
          }}

          void _resetTimer() {{
            _pauseTimer();
            setState(() => _remainingSeconds = _defaultDuration);
          }}

          void _showComplete() {{
            showDialog(
              context: context,
              builder: (ctx) => AlertDialog(
                title: const Text('Complete!'),
                content: const Text('Great work! Take a short break.'),
                actions: [
                  TextButton(
                    onPressed: () {{
                      Navigator.of(ctx).pop();
                      _resetTimer();
                    }},
                    child: const Text('OK'),
                  ),
                ],
              ),
            );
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
                backgroundColor: Theme.of(context).colorScheme.inversePrimary,
                title: const Text('{display_name}'),
              ),
              body: Center(
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      '{user_value}',
                      style: Theme.of(context).textTheme.bodyLarge,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 40),
                    Text(
                      _timeDisplay,
                      style: Theme.of(context).textTheme.displayLarge?.copyWith(
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    const SizedBox(height: 40),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        FilledButton.icon(
                          onPressed: _isRunning ? _pauseTimer : _startTimer,
                          icon: Icon(_isRunning ? Icons.pause : Icons.play_arrow),
                          label: Text(_isRunning ? 'Pause' : 'Start'),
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
    ''')


def generate_list_detail(appspec: dict) -> str:
    """Generate main.dart for list/detail template."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    user_value = _escape_dart_string(appspec.get("user_value", appspec["app"]["display_name"]))
    return dedent(f'''\
        import 'package:flutter/material.dart';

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
                colorScheme: ColorScheme.fromSeed(seedColor: Colors.teal),
                useMaterial3: true,
              ),
              home: const HomePage(),
            );
          }}
        }}

        class HomePage extends StatefulWidget {{
          const HomePage({{super.key}});

          @override
          State<HomePage> createState() => _HomePageState();
        }}

        class _HomePageState extends State<HomePage> {{
          final List<String> _items = [];
          final TextEditingController _controller = TextEditingController();

          void _addItem() {{
            final text = _controller.text.trim();
            if (text.isEmpty) return;
            setState(() {{
              _items.add(text);
              _controller.clear();
            }});
          }}

          void _removeItem(int index) {{
            setState(() => _items.removeAt(index));
          }}

          @override
          void dispose() {{
            _controller.dispose();
            super.dispose();
          }}

          @override
          Widget build(BuildContext context) {{
            return Scaffold(
              appBar: AppBar(
                backgroundColor: Theme.of(context).colorScheme.inversePrimary,
                title: const Text('{display_name}'),
              ),
              body: Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _controller,
                            decoration: const InputDecoration(
                              hintText: 'Add item...',
                              border: OutlineInputBorder(),
                            ),
                            onSubmitted: (_) => _addItem(),
                          ),
                        ),
                        const SizedBox(width: 8),
                        IconButton.filled(
                          onPressed: _addItem,
                          icon: const Icon(Icons.add),
                        ),
                      ],
                    ),
                  ),
                  Expanded(
                    child: _items.isEmpty
                        ? Center(
                            child: Text(
                              '{user_value}',
                              style: Theme.of(context).textTheme.bodyLarge,
                              textAlign: TextAlign.center,
                            ),
                          )
                        : ListView.builder(
                            itemCount: _items.length,
                            itemBuilder: (context, index) => ListTile(
                              title: Text(_items[index]),
                              trailing: IconButton(
                                icon: const Icon(Icons.delete_outline),
                                onPressed: () => _removeItem(index),
                              ),
                            ),
                          ),
                  ),
                ],
              ),
            );
          }}
        }}
    ''')


def generate_single_tool_utility(appspec: dict) -> str:
    """Generate main.dart for single tool/utility template."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    user_value = _escape_dart_string(appspec.get("user_value", appspec["app"]["display_name"]))
    return dedent(f'''\
        import 'package:flutter/material.dart';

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
            );
          }}
        }}

        class HomePage extends StatefulWidget {{
          const HomePage({{super.key}});

          @override
          State<HomePage> createState() => _HomePageState();
        }}

        class _HomePageState extends State<HomePage> {{
          final TextEditingController _inputController = TextEditingController();
          String _result = '';

          void _process() {{
            final input = _inputController.text.trim();
            if (input.isEmpty) return;
            setState(() {{
              _result = 'Processed: $input';
            }});
          }}

          @override
          void dispose() {{
            _inputController.dispose();
            super.dispose();
          }}

          @override
          Widget build(BuildContext context) {{
            return Scaffold(
              appBar: AppBar(
                backgroundColor: Theme.of(context).colorScheme.inversePrimary,
                title: const Text('{display_name}'),
              ),
              body: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      '{user_value}',
                      style: Theme.of(context).textTheme.bodyLarge,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 32),
                    TextField(
                      controller: _inputController,
                      decoration: const InputDecoration(
                        hintText: 'Enter value...',
                        border: OutlineInputBorder(),
                      ),
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      onPressed: _process,
                      child: const Text('Process'),
                    ),
                    const SizedBox(height: 24),
                    if (_result.isNotEmpty)
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Text(
                            _result,
                            style: Theme.of(context).textTheme.headlineSmall,
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            );
          }}
        }}
    ''')


def generate_quiz_game(appspec: dict) -> str:
    """Generate main.dart for quiz/game template."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    return dedent(f'''\
        import 'package:flutter/material.dart';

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
                colorScheme: ColorScheme.fromSeed(seedColor: Colors.orange),
                useMaterial3: true,
              ),
              home: const HomePage(),
            );
          }}
        }}

        class HomePage extends StatefulWidget {{
          const HomePage({{super.key}});

          @override
          State<HomePage> createState() => _HomePageState();
        }}

        class _HomePageState extends State<HomePage> {{
          int _score = 0;
          int _questionIndex = 0;

          final List<Map<String, dynamic>> _questions = [
            {{
              'question': 'What is 2 + 2?',
              'options': ['3', '4', '5'],
              'correct': 1,
            }},
            {{
              'question': 'What is the capital of France?',
              'options': ['London', 'Berlin', 'Paris'],
              'correct': 2,
            }},
            {{
              'question': 'Which planet is closest to the Sun?',
              'options': ['Mercury', 'Venus', 'Earth'],
              'correct': 0,
            }},
          ];

          void _answer(int index) {{
            if (index == _questions[_questionIndex]['correct']) {{
              _score++;
            }}
            setState(() {{
              _questionIndex++;
            }});
          }}

          void _restart() {{
            setState(() {{
              _score = 0;
              _questionIndex = 0;
            }});
          }}

          @override
          Widget build(BuildContext context) {{
            if (_questionIndex >= _questions.length) {{
              return Scaffold(
                appBar: AppBar(title: const Text('{display_name}')),
                body: Center(
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Text('Score: $_score / ${{_questions.length}}',
                          style: Theme.of(context).textTheme.headlineMedium),
                      const SizedBox(height: 24),
                      FilledButton(onPressed: _restart, child: const Text('Play Again')),
                    ],
                  ),
                ),
              );
            }}

            final q = _questions[_questionIndex];
            return Scaffold(
              appBar: AppBar(
                backgroundColor: Theme.of(context).colorScheme.inversePrimary,
                title: const Text('{display_name}'),
              ),
              body: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text('Question ${{_questionIndex + 1}} / ${{_questions.length}}',
                        style: Theme.of(context).textTheme.bodySmall),
                    const SizedBox(height: 16),
                    Text(q['question'], style: Theme.of(context).textTheme.headlineSmall),
                    const SizedBox(height: 32),
                    ...List.generate(
                      (q['options'] as List).length,
                      (i) => Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: SizedBox(
                          width: double.infinity,
                          child: OutlinedButton(
                            onPressed: () => _answer(i),
                            child: Text(q['options'][i]),
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            );
          }}
        }}
    ''')


def generate_form_submit(appspec: dict) -> str:
    """Generate main.dart for form/submit template."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    user_value = _escape_dart_string(appspec.get("user_value", appspec["app"]["display_name"]))
    return dedent(f'''\
        import 'package:flutter/material.dart';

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
                colorScheme: ColorScheme.fromSeed(seedColor: Colors.green),
                useMaterial3: true,
              ),
              home: const HomePage(),
            );
          }}
        }}

        class HomePage extends StatefulWidget {{
          const HomePage({{super.key}});

          @override
          State<HomePage> createState() => _HomePageState();
        }}

        class _HomePageState extends State<HomePage> {{
          final _formKey = GlobalKey<FormState>();
          final _nameController = TextEditingController();
          final _messageController = TextEditingController();
          bool _submitted = false;

          void _submit() {{
            if (_formKey.currentState!.validate()) {{
              setState(() => _submitted = true);
            }}
          }}

          void _reset() {{
            _nameController.clear();
            _messageController.clear();
            setState(() => _submitted = false);
          }}

          @override
          void dispose() {{
            _nameController.dispose();
            _messageController.dispose();
            super.dispose();
          }}

          @override
          Widget build(BuildContext context) {{
            return Scaffold(
              appBar: AppBar(
                backgroundColor: Theme.of(context).colorScheme.inversePrimary,
                title: const Text('{display_name}'),
              ),
              body: Padding(
                padding: const EdgeInsets.all(24),
                child: _submitted
                    ? Center(
                        child: Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            const Icon(Icons.check_circle, size: 64, color: Colors.green),
                            const SizedBox(height: 16),
                            const Text('Submitted successfully!'),
                            const SizedBox(height: 24),
                            OutlinedButton(onPressed: _reset, child: const Text('Submit Another')),
                          ],
                        ),
                      )
                    : Form(
                        key: _formKey,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Text('{user_value}',
                                style: Theme.of(context).textTheme.bodyLarge),
                            const SizedBox(height: 24),
                            TextFormField(
                              controller: _nameController,
                              decoration: const InputDecoration(
                                labelText: 'Name',
                                border: OutlineInputBorder(),
                              ),
                              validator: (v) =>
                                  (v == null || v.trim().isEmpty) ? 'Required' : null,
                            ),
                            const SizedBox(height: 16),
                            TextFormField(
                              controller: _messageController,
                              decoration: const InputDecoration(
                                labelText: 'Message',
                                border: OutlineInputBorder(),
                              ),
                              maxLines: 4,
                              validator: (v) =>
                                  (v == null || v.trim().isEmpty) ? 'Required' : null,
                            ),
                            const SizedBox(height: 24),
                            FilledButton(onPressed: _submit, child: const Text('Submit')),
                          ],
                        ),
                      ),
              ),
            );
          }}
        }}
    ''')


def generate_media_viewer(appspec: dict) -> str:
    """Generate main.dart for media viewer template."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    return dedent(f'''\
        import 'package:flutter/material.dart';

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
                colorScheme: ColorScheme.fromSeed(seedColor: Colors.indigo),
                useMaterial3: true,
              ),
              home: const HomePage(),
            );
          }}
        }}

        class HomePage extends StatefulWidget {{
          const HomePage({{super.key}});

          @override
          State<HomePage> createState() => _HomePageState();
        }}

        class _HomePageState extends State<HomePage> {{
          int _currentIndex = 0;

          final List<Map<String, String>> _items = [
            {{'title': 'Mountain', 'color': '0xFF4CAF50'}},
            {{'title': 'Ocean', 'color': '0xFF2196F3'}},
            {{'title': 'Sunset', 'color': '0xFFFF9800'}},
            {{'title': 'Forest', 'color': '0xFF388E3C'}},
          ];

          @override
          Widget build(BuildContext context) {{
            return Scaffold(
              appBar: AppBar(
                backgroundColor: Theme.of(context).colorScheme.inversePrimary,
                title: const Text('{display_name}'),
              ),
              body: Column(
                children: [
                  Expanded(
                    child: PageView.builder(
                      itemCount: _items.length,
                      onPageChanged: (i) => setState(() => _currentIndex = i),
                      itemBuilder: (context, index) {{
                        final item = _items[index];
                        return Container(
                          margin: const EdgeInsets.all(16),
                          decoration: BoxDecoration(
                            color: Color(int.parse(item['color']!)),
                            borderRadius: BorderRadius.circular(16),
                          ),
                          child: Center(
                            child: Text(
                              item['title']!,
                              style: Theme.of(context)
                                  .textTheme
                                  .headlineLarge
                                  ?.copyWith(color: Colors.white),
                            ),
                          ),
                        );
                      }},
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Text('${{_currentIndex + 1}} / ${{_items.length}}'),
                  ),
                ],
              ),
            );
          }}
        }}
    ''')


# --- Product-tier generation helpers ---

CATEGORY_COLORS_DEFAULT = {
    "productivity": "5C6BC0",
    "utility": "1E88E5",
    "health_fitness": "43A047",
    "lifestyle": "8E24AA",
    "entertainment": "FB8C00",
    "education": "00ACC1",
    "finance": "00897B",
    "social": "E53935",
    "travel": "3949AB",
    "food_drink": "F4511E",
}

CATEGORY_KPI_DEFAULTS = {
    "productivity": [("Tasks", "12"), ("Done", "8"), ("Streak", "5d")],
    "health_fitness": [("Workouts", "24"), ("Calories", "1.2k"), ("Streak", "7d")],
    "finance": [("Balance", "$4.8k"), ("Savings", "$1.2k"), ("Txns", "47")],
    "lifestyle": [("Items", "36"), ("Rooms", "8"), ("Value", "$12k")],
    "utility": [("Uses", "142"), ("Saved", "3h"), ("Items", "28")],
    "entertainment": [("Played", "89"), ("Score", "2.4k"), ("Level", "12")],
    "education": [("Learned", "156"), ("Streak", "14d"), ("Score", "92%")],
    "social": [("Friends", "48"), ("Posts", "127"), ("Likes", "1.8k")],
    "travel": [("Trips", "12"), ("Places", "34"), ("Miles", "8.2k")],
    "food_drink": [("Recipes", "45"), ("Cooked", "28"), ("Saved", "67")],
}

CATEGORY_SAMPLE_DATA_DEFAULTS = {
    "productivity": [
        {"title": "Review project plan", "subtitle": "Due today", "icon": "Icons.check_circle_outline"},
        {"title": "Send weekly report", "subtitle": "Due tomorrow", "icon": "Icons.description"},
        {"title": "Team standup notes", "subtitle": "Completed", "icon": "Icons.groups"},
        {"title": "Update roadmap", "subtitle": "This week", "icon": "Icons.map"},
    ],
    "health_fitness": [
        {"title": "Morning Run", "subtitle": "30 min - 320 cal", "icon": "Icons.directions_run"},
        {"title": "Yoga Flow", "subtitle": "45 min - 180 cal", "icon": "Icons.self_improvement"},
        {"title": "HIIT Session", "subtitle": "20 min - 250 cal", "icon": "Icons.fitness_center"},
        {"title": "Evening Walk", "subtitle": "40 min - 150 cal", "icon": "Icons.directions_walk"},
    ],
    "finance": [
        {"title": "Grocery Shopping", "subtitle": "-$45.20", "icon": "Icons.shopping_cart"},
        {"title": "Salary Deposit", "subtitle": "+$3,200", "icon": "Icons.account_balance"},
        {"title": "Electric Bill", "subtitle": "-$78.50", "icon": "Icons.bolt"},
        {"title": "Coffee Shop", "subtitle": "-$5.40", "icon": "Icons.coffee"},
    ],
    "lifestyle": [
        {"title": "Living Room Lamp", "subtitle": "Furniture - Good", "icon": "Icons.light"},
        {"title": "Kitchen Mixer", "subtitle": "Appliance - Replace", "icon": "Icons.kitchen"},
        {"title": "Garden Tools", "subtitle": "Outdoor - Good", "icon": "Icons.yard"},
        {"title": "Bookshelf", "subtitle": "Furniture - Good", "icon": "Icons.menu_book"},
    ],
}

# Field-name → Material icon mapping for product-tier list items when AppSpec
# domains don't match the CRM pattern. Hit order in _resolve_sample_data:
# CRM branch → field name in this map → entity icon → Icons.circle.
FIELD_ICON_MAP = {
    "severity": "Icons.warning_amber",
    "room": "Icons.room",
    "value": "Icons.attach_money",
    "status": "Icons.circle_outlined",
    "photo_required": "Icons.photo_camera",
    "condition": "Icons.check_circle",
}

DEFAULT_DETAIL_LABELS = [("Item", "title", "Item"), ("Details", "subtitle", "Details"), ("Notes", "follow_up_note", "No notes recorded")]

# CRM (field_visit) AppSpecs already shipped with these labels in PR #12; keep
# them verbatim so the existing fixtures and screenshots don't regress.
CRM_DETAIL_LABELS = [
    ("Customer", "customer", "Customer"),
    ("Next action", "next_action", "Next action pending"),
    ("Priority", "priority", "Priority unset"),
    ("Due", "due_date", "Due date unset"),
    ("Status", "status", "Status unset"),
    ("Follow-up log", "follow_up_note", "No follow-up note recorded yet."),
]


def _title_case_field(field: str) -> str:
    """Convert snake_case field name to Title Case label."""
    return " ".join(part.capitalize() for part in str(field).split("_") if part)


def _resolve_entity_icon(appspec: dict) -> str | None:
    """Return Dart `Icons.<name>` for domain.entities[0].icon, or None if absent."""
    domain = appspec.get("domain", {}) if isinstance(appspec.get("domain"), dict) else {}
    entities = domain.get("entities") if isinstance(domain.get("entities"), list) else None
    if not entities:
        return None
    first = entities[0]
    if not isinstance(first, dict):
        return None
    icon = first.get("icon")
    if not icon or not isinstance(icon, str):
        return None
    icon = icon.strip()
    if icon.startswith("Icons."):
        return icon
    return f"Icons.{icon}"


def _resolve_detail_field_labels(appspec: dict) -> list[tuple[str, str, str]]:
    """Return [(label, item_key, fallback_text), ...] for DetailPage rows.

    CRM-shape AppSpecs (entities[0].fields contains 'customer' + 'next_action')
    keep PR #12 labels. Other domains derive labels from entities[0].fields via
    snake_case → Title Case. Empty/missing entities fall back to Item/Details/Notes.
    """
    domain = appspec.get("domain", {}) if isinstance(appspec.get("domain"), dict) else {}
    entities = domain.get("entities") if isinstance(domain.get("entities"), list) else None
    if not entities or not isinstance(entities[0], dict):
        return list(DEFAULT_DETAIL_LABELS)
    fields = entities[0].get("fields")
    if not isinstance(fields, list) or not fields:
        return list(DEFAULT_DETAIL_LABELS)
    field_set = {str(f).strip() for f in fields if str(f).strip()}
    if {"customer", "next_action"} <= field_set:
        return list(CRM_DETAIL_LABELS)
    rows: list[tuple[str, str, str]] = []
    for field in fields:
        key = str(field).strip()
        if not key:
            continue
        label = _title_case_field(key)
        rows.append((label, key, label))
    return rows or list(DEFAULT_DETAIL_LABELS)


def _build_detail_card_body(detail_rows: list[tuple[str, str, str]]) -> str:
    """Render Dart Column children for DetailPage's Card from detail_rows.

    CRM rows preserve PR #12's headline + middle rows + Divider + Follow-up log
    layout. Non-CRM rows render the first row as headline and the remainder as
    _detailRow calls.
    """
    if not detail_rows:
        detail_rows = list(DEFAULT_DETAIL_LABELS)
    is_crm = detail_rows == list(CRM_DETAIL_LABELS)
    indent = " " * 26
    lines: list[str] = []

    head_label, head_key, head_fallback = detail_rows[0]
    lines.append(
        f"{indent}Text('{_escape_dart_string(head_label)}', style: theme.textTheme.labelLarge?.copyWith(color: colorScheme.primary)),"
    )
    lines.append(
        f"{indent}Text(value('{head_key}', value('title', '{_escape_dart_string(head_fallback)}')), style: theme.textTheme.headlineSmall),"
    )
    lines.append(f"{indent}const SizedBox(height: 16),")

    middle_rows = detail_rows[1:-1] if is_crm else detail_rows[1:]
    for label, key, fallback in middle_rows:
        # PR #12 next_action falls back to subtitle; rest fall back to their own fallback text
        if is_crm and key == "next_action":
            value_expr = f"value('{key}', value('subtitle', '{_escape_dart_string(fallback)}'))"
        else:
            value_expr = f"value('{key}', '{_escape_dart_string(fallback)}')"
        lines.append(
            f"{indent}_detailRow('{_escape_dart_string(label)}', {value_expr}),"
        )

    if is_crm:
        tail_label, tail_key, tail_fallback = detail_rows[-1]
        lines.append(f"{indent}const Divider(height: 28),")
        lines.append(
            f"{indent}Text('{_escape_dart_string(tail_label)}', style: theme.textTheme.titleMedium),"
        )
        lines.append(f"{indent}const SizedBox(height: 8),")
        lines.append(
            f"{indent}Text(value('{tail_key}', '{_escape_dart_string(tail_fallback)}')),"
        )
    return "\n".join(lines)


def _escape_dart_string(text: str) -> str:
    """Escape characters that would break single-quoted Dart string literals."""
    return str(text).replace('\\', '\\\\').replace("'", "\\'").replace('$', '\\$')


def _resolve_color(appspec: dict) -> str:
    """Return hex color (without #) from visual.primary_color or category default."""
    visual = appspec.get("visual", {})
    color = visual.get("primary_color", "")
    if color and color.startswith("#") and len(color) == 7:
        return color[1:]
    category = appspec.get("app", {}).get("category", "utility")
    return CATEGORY_COLORS_DEFAULT.get(category, "1E88E5")


def _resolve_sample_data(appspec: dict) -> list:
    """Return sample data items from domain.sample_data or category defaults.

    Non-CRM domains pick icons via FIELD_ICON_MAP first, then domain.entities[0].icon,
    finally Icons.circle. Original fields pass through so DetailPage rows can render.
    """
    domain = appspec.get("domain", {})
    sample_data = domain.get("sample_data", []) if isinstance(domain, dict) else []
    if sample_data:
        entity_icon = _resolve_entity_icon(appspec)
        items = []
        for item in sample_data[:5]:
            if not isinstance(item, dict):
                continue
            if {"customer", "next_action"} <= set(item.keys()):
                title = str(item.get("customer") or "Customer")
                subtitle_bits = [
                    str(item.get("next_action") or "Next action pending"),
                    str(item.get("priority") or "Priority unset"),
                    str(item.get("due_date") or "Due date unset"),
                    str(item.get("status") or "Status unset"),
                ]
                items.append({
                    "title": title,
                    "subtitle": " · ".join(bit for bit in subtitle_bits if bit),
                    "icon": "Icons.groups",
                    "customer": title,
                    "next_action": str(item.get("next_action") or ""),
                    "priority": str(item.get("priority") or ""),
                    "due_date": str(item.get("due_date") or ""),
                    "status": str(item.get("status") or ""),
                    "follow_up_note": str(item.get("follow_up_note") or ""),
                })
                continue
            keys = list(item.keys())
            if not keys:
                continue
            title_key = keys[0]
            title = str(item.get(title_key, "Item"))
            non_title_keys = [k for k in keys[1:] if item.get(k) not in (None, "")]
            subtitle_bits = [str(item.get(k)) for k in non_title_keys[:2]]
            subtitle = " · ".join(bit for bit in subtitle_bits if bit)
            icon = "Icons.circle"
            for key in keys:
                if key in FIELD_ICON_MAP:
                    icon = FIELD_ICON_MAP[key]
                    break
            else:
                if entity_icon:
                    icon = entity_icon
            entry = {"title": title, "subtitle": subtitle, "icon": icon}
            for key in keys:
                value = item.get(key)
                if value in (None, ""):
                    continue
                entry.setdefault(key, str(value))
            items.append(entry)
        if items:
            return items
    category = appspec.get("app", {}).get("category", "utility")
    return CATEGORY_SAMPLE_DATA_DEFAULTS.get(
        category, CATEGORY_SAMPLE_DATA_DEFAULTS["productivity"]
    )


def _resolve_kpis(appspec: dict) -> list:
    """Return KPI tuples (label, value) for the category."""
    domain = appspec.get("domain", {}) if isinstance(appspec.get("domain"), dict) else {}
    if isinstance(domain.get("kpis"), list) and domain["kpis"]:
        return [tuple(item) for item in domain["kpis"][:3]]
    category = appspec.get("app", {}).get("category", "utility")
    return CATEGORY_KPI_DEFAULTS.get(category, CATEGORY_KPI_DEFAULTS["productivity"])


def _build_product_main_dart(appspec: dict) -> str:
    """Generate product-tier main.dart with hero, KPI, nav, rich lists."""
    display_name = _escape_dart_string(appspec["app"]["display_name"])
    domain = appspec.get("domain", {}) if isinstance(appspec.get("domain"), dict) else {}
    raw_tagline = domain.get("scenario") or "Product workspace with actionable status readback"
    product_tagline = _escape_dart_string(str(raw_tagline).replace("_", " ").title()[:72])
    color_hex = _resolve_color(appspec)
    kpis = _resolve_kpis(appspec)
    items = _resolve_sample_data(appspec)
    detail_rows = _resolve_detail_field_labels(appspec)

    # Build KPI cards source (escape values that may contain $ or ')
    kpi_cards = ",\n            ".join(
        f"_buildKpiCard('{_escape_dart_string(label)}', '{_escape_dart_string(value)}')"
        for label, value in kpis
    )

    # Build list items source (escape titles/subtitles and preserve any extra string fields)
    reserved_keys = {"title", "subtitle", "icon"}
    list_item_lines = []
    for item in items:
        t = _escape_dart_string(item["title"])
        s = _escape_dart_string(item["subtitle"])
        ic = item["icon"]
        extra = "".join(
            f", '{key}': '{_escape_dart_string(item.get(key) or '')}'"
            for key in item.keys()
            if key not in reserved_keys and item.get(key)
        )
        list_item_lines.append(f"    {{'title': '{t}', 'subtitle': '{s}', 'icon': {ic}{extra}}},")
    list_items = "\n".join(list_item_lines)

    detail_card_body = _build_detail_card_body(detail_rows)
    appbar_fallback = _escape_dart_string(detail_rows[0][0] if detail_rows else "Item")

    return dedent(f'''\
        import 'package:flutter/material.dart';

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
                colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF{color_hex})),
                useMaterial3: true,
              ),
              home: const MainShell(),
              debugShowCheckedModeBanner: false,
            );
          }}
        }}

        class MainShell extends StatefulWidget {{
          const MainShell({{super.key}});

          @override
          State<MainShell> createState() => _MainShellState();
        }}

        class _MainShellState extends State<MainShell> {{
          int _selectedIndex = 0;

          @override
          Widget build(BuildContext context) {{
            return Scaffold(
              body: IndexedStack(
                index: _selectedIndex,
                children: const [
                  HomeTab(),
                  ListTab(),
                  SettingsTab(),
                ],
              ),
              bottomNavigationBar: NavigationBar(
                selectedIndex: _selectedIndex,
                onDestinationSelected: (index) {{
                  setState(() => _selectedIndex = index);
                }},
                destinations: const [
                  NavigationDestination(icon: Icon(Icons.home), label: 'Home'),
                  NavigationDestination(icon: Icon(Icons.list_alt), label: 'Items'),
                  NavigationDestination(icon: Icon(Icons.settings), label: 'Settings'),
                ],
              ),
            );
          }}
        }}

        class HomeTab extends StatelessWidget {{
          const HomeTab({{super.key}});

          @override
          Widget build(BuildContext context) {{
            final theme = Theme.of(context);
            final colorScheme = theme.colorScheme;

            return SafeArea(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // Hero card
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(24),
                      decoration: BoxDecoration(
                        gradient: LinearGradient(
                          colors: [colorScheme.primary, colorScheme.tertiary],
                          begin: Alignment.topLeft,
                          end: Alignment.bottomRight,
                        ),
                        borderRadius: BorderRadius.circular(20),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(Icons.auto_awesome, color: colorScheme.onPrimary, size: 32),
                          const SizedBox(height: 12),
                          Text(
                            '{display_name}',
                            style: theme.textTheme.headlineSmall?.copyWith(
                              color: colorScheme.onPrimary,
                              fontWeight: FontWeight.bold,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            '{product_tagline}',
                            style: theme.textTheme.bodyMedium?.copyWith(
                              color: colorScheme.onPrimary.withOpacity(0.85),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 20),
                    // KPI row
                    Row(
                      children: [
                        {kpi_cards}
                      ],
                    ),
                    const SizedBox(height: 24),
                    // Action button
                    SizedBox(
                      width: double.infinity,
                      child: FilledButton.icon(
                        onPressed: () {{}},
                        icon: const Icon(Icons.add),
                        label: const Text('Get Started'),
                      ),
                    ),
                  ],
                ),
              ),
            );
          }}

          Widget _buildKpiCard(String label, String value) {{
            return Expanded(
              child: Builder(
                builder: (context) {{
                  final colorScheme = Theme.of(context).colorScheme;
                  return Card(
                    child: Padding(
                      padding: const EdgeInsets.symmetric(vertical: 16, horizontal: 12),
                      child: Column(
                        children: [
                          Text(
                            value,
                            style: Theme.of(context).textTheme.titleLarge?.copyWith(
                              fontWeight: FontWeight.bold,
                              color: colorScheme.primary,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            label,
                            style: Theme.of(context).textTheme.bodySmall?.copyWith(
                              color: colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ],
                      ),
                    ),
                  );
                }},
              ),
            );
          }}
        }}

        class ListTab extends StatelessWidget {{
          const ListTab({{super.key}});

          static const List<Map<String, dynamic>> _items = [
            {list_items}
          ];

          @override
          Widget build(BuildContext context) {{
            final theme = Theme.of(context);
            final colorScheme = theme.colorScheme;

            return SafeArea(
              child: _items.isEmpty
                  ? Center(
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Icon(Icons.inbox, size: 64, color: colorScheme.outline),
                          const SizedBox(height: 16),
                          Text('No items yet', style: theme.textTheme.bodyLarge),
                        ],
                      ),
                    )
                  : ListView.builder(
                      padding: const EdgeInsets.all(16),
                      itemCount: _items.length,
                      itemBuilder: (context, index) {{
                        final item = _items[index];
                        return Card(
                          margin: const EdgeInsets.only(bottom: 12),
                          child: ListTile(
                            leading: CircleAvatar(
                              backgroundColor: colorScheme.primaryContainer,
                              child: Icon(item['icon'] as IconData, color: colorScheme.primary),
                            ),
                            title: Text(item['title'] as String),
                            subtitle: Text(item['subtitle'] as String),
                            trailing: Icon(Icons.chevron_right, color: colorScheme.outline),
                            onTap: () => Navigator.of(context).push(
                              MaterialPageRoute(
                                builder: (_) => DetailPage(item: item),
                              ),
                            ),
                          ),
                        );
                      }},
                    ),
            );
          }}
        }}

        class DetailPage extends StatelessWidget {{
          const DetailPage({{super.key, required this.item}});

          final Map<String, dynamic> item;

          @override
          Widget build(BuildContext context) {{
            final theme = Theme.of(context);
            final colorScheme = theme.colorScheme;
            String value(String key, String fallback) => (item[key] as String?)?.isNotEmpty == true ? item[key] as String : fallback;

            return Scaffold(
              appBar: AppBar(title: Text(value('title', '{appbar_fallback}'))),
              body: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(18),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
{detail_card_body}
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            );
          }}

          Widget _detailRow(String label, String value) {{
            return Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SizedBox(width: 96, child: Text(label, style: const TextStyle(fontWeight: FontWeight.w600))),
                  Expanded(child: Text(value)),
                ],
              ),
            );
          }}
        }}

        class SettingsTab extends StatelessWidget {{
          const SettingsTab({{super.key}});

          @override
          Widget build(BuildContext context) {{
            final theme = Theme.of(context);
            final colorScheme = theme.colorScheme;

            return SafeArea(
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  const SizedBox(height: 20),
                  CircleAvatar(
                    radius: 40,
                    backgroundColor: colorScheme.primaryContainer,
                    child: Icon(Icons.auto_awesome, size: 40, color: colorScheme.primary),
                  ),
                  const SizedBox(height: 16),
                  Text(
                    '{display_name}',
                    style: theme.textTheme.headlineSmall,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Version 1.0.0',
                    style: theme.textTheme.bodyMedium?.copyWith(color: colorScheme.outline),
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 32),
                  Card(
                    child: Column(
                      children: [
                        ListTile(
                          leading: const Icon(Icons.palette),
                          title: const Text('Appearance'),
                          subtitle: const Text('Theme and display settings'),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () {{}},
                        ),
                        const Divider(height: 1),
                        ListTile(
                          leading: const Icon(Icons.info_outline),
                          title: const Text('About'),
                          subtitle: const Text('App information and licenses'),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () {{}},
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            );
          }}
        }}
    ''')


def _has_product_tier_fields(appspec: dict) -> bool:
    """Check if appspec has visual or domain fields AND a compatible template.

    Specialized templates (timer_tracker, quiz_game, media_viewer, form_submit)
    have purpose-built UIs that the generic product-tier layout would override.
    Product-tier only activates for list_detail and single_tool_utility templates.
    """
    if not (appspec.get("visual") or appspec.get("domain")):
        return False
    template = appspec.get("app", {}).get("template", "")
    # Only these templates benefit from the generic hero+KPI+list layout
    product_tier_templates = {"list_detail", "single_tool_utility"}
    return template in product_tier_templates


TEMPLATE_GENERATORS = {
    "timer_tracker": generate_timer_tracker,
    "list_detail": generate_list_detail,
    "single_tool_utility": generate_single_tool_utility,
    "quiz_game": generate_quiz_game,
    "form_submit": generate_form_submit,
    "media_viewer": generate_media_viewer,
}


def generate_project(appspec: dict, output_dir: Path, flutter_bin: str, platforms: list[str] | None = None) -> dict:
    """Generate complete Flutter project from AppSpec. Returns summary dict."""
    template = appspec["app"]["template"]
    display_name = appspec["app"]["display_name"]
    project_name = slugify_dart(appspec.get("name", display_name))

    selected_platforms = platforms or appspec.get("app", {}).get("platforms") or ["android"]
    if isinstance(selected_platforms, str):
        selected_platforms = [selected_platforms]
    selected_platforms = [p for p in selected_platforms if p in {"android", "ios"}] or ["android"]

    # 1. flutter create
    print(f"[template-runtime] Creating Flutter project: {project_name}", file=sys.stderr)
    project_dir = run_flutter_create(flutter_bin, project_name, output_dir, selected_platforms)

    # 2. Generate main.dart from template (product-tier if visual/domain present)
    if _has_product_tier_fields(appspec):
        main_dart = _build_product_main_dart(appspec)
        print("[template-runtime] Using product-tier template", file=sys.stderr)
    else:
        if appspec.get("visual") or appspec.get("domain"):
            ignored = [field for field in ("visual", "domain") if appspec.get(field)]
            print(
                f"[template-runtime] warning: template={template} ignores "
                f"{'/'.join(ignored)} fields; product-tier only activates for "
                f"list_detail and single_tool_utility",
                file=sys.stderr,
            )
        generator = TEMPLATE_GENERATORS.get(template, generate_single_tool_utility)
        main_dart = generator(appspec)
    main_path = project_dir / "lib" / "main.dart"
    main_path.write_text(main_dart, encoding="utf-8")
    print(f"[template-runtime] Wrote {main_path}", file=sys.stderr)

    # 3. Replace flutter create's default counter test with an app-specific smoke test
    test_path = project_dir / "test" / "widget_test.dart"
    test_path.write_text(_generate_widget_test(appspec, project_name), encoding="utf-8")
    print(f"[template-runtime] Wrote {test_path}", file=sys.stderr)

    # 4. Update pubspec.yaml display name
    pubspec_path = project_dir / "pubspec.yaml"
    pubspec_text = pubspec_path.read_text(encoding="utf-8")
    pubspec_text = pubspec_text.replace(
        f"description: A new Flutter project.",
        f"description: {appspec.get('user_value', display_name)[:80]}",
    )
    pubspec_path.write_text(pubspec_text, encoding="utf-8")

    # 5. Run flutter analyze
    print("[template-runtime] Running flutter analyze...", file=sys.stderr)
    analyze_result = subprocess.run(
        [flutter_bin, "analyze", "--no-fatal-infos"],
        cwd=str(project_dir),
        capture_output=True,
        text=True,
        timeout=180,
    )
    analyze_passed = analyze_result.returncode == 0
    analyze_output = analyze_result.stdout + analyze_result.stderr

    # 6. Build summary
    summary = {
        "project_name": project_name,
        "project_dir": str(project_dir),
        "template": template,
        "display_name": display_name,
        "platforms": selected_platforms,
        "platform_dirs": {
            platform: str(project_dir / platform)
            for platform in selected_platforms
            if (project_dir / platform).exists()
        },
        "flutter_analyze_passed": analyze_passed,
        "flutter_analyze_output": analyze_output.strip()[-2000:],  # last 2k chars
        "files_generated": [
            str(p.relative_to(project_dir))
            for p in sorted(project_dir.rglob("*.dart"))
        ],
        "blocker": None if analyze_passed else f"flutter analyze failed: {analyze_output.strip()[-500:]}",
    }

    # Write summary to project dir
    summary_path = project_dir / "generation_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[template-runtime] Summary: {summary_path}", file=sys.stderr)

    return summary


def main():
    parser = argparse.ArgumentParser(description="Generate Flutter project from AppSpec")
    parser.add_argument("appspec", help="Path to compiled AppSpec (YAML/JSON)")
    parser.add_argument("--output-dir", "-o", default="./output",
                        help="Directory to create project in (default: ./output)")
    parser.add_argument("--flutter", default="flutter",
                        help="Path to flutter binary (default: flutter)")
    parser.add_argument("--platforms", default=None,
                        help="Comma-separated Flutter platforms to scaffold (default: AppSpec app.platforms or android)")
    parser.add_argument("--json", action="store_true", help="Print summary as JSON to stdout")
    args = parser.parse_args()

    appspec = load_appspec(args.appspec)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    platforms = [p.strip() for p in args.platforms.split(",") if p.strip()] if args.platforms else None
    summary = generate_project(appspec, output_dir, args.flutter, platforms)

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if summary["flutter_analyze_passed"] else "BLOCKED"
        print(f"\n[{status}] Project generated at: {summary['project_dir']}")
        if summary["blocker"]:
            print(f"  Blocker: {summary['blocker']}")


if __name__ == "__main__":
    main()
