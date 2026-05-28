import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

class AppConstants {
  static const appName = 'Focus Field Pulse';
  static const storageKey = 'focus_field_pulse_entries_v1';
  static const spacingXs = 6.0;
  static const spacingSm = 10.0;
  static const spacingMd = 16.0;
  static const spacingLg = 24.0;
  static const spacingXl = 32.0;
  static const radius = 12.0;
  static const animationDuration = Duration(milliseconds: 300);
  static const categories = <String>[
    'Deep Work',
    'Admin',
    'Learning',
    'Wellbeing',
  ];
  static const states = <String>[
    'Queued',
    'In Progress',
    'Complete',
    'At Risk',
  ];
}

@immutable
class FocusEntry {
  const FocusEntry({
    required this.id,
    required this.title,
    required this.category,
    required this.state,
    required this.note,
    required this.createdAt,
    required this.history,
  });

  final String id;
  final String title;
  final String category;
  final String state;
  final String note;
  final DateTime createdAt;
  final List<String> history;

  FocusEntry copyWith({
    String? title,
    String? category,
    String? state,
    String? note,
    List<String>? history,
  }) {
    return FocusEntry(
      id: id,
      title: title ?? this.title,
      category: category ?? this.category,
      state: state ?? this.state,
      note: note ?? this.note,
      createdAt: createdAt,
      history: history ?? this.history,
    );
  }

  Map<String, dynamic> toJson() => <String, dynamic>{
    'id': id,
    'title': title,
    'category': category,
    'state': state,
    'note': note,
    'createdAt': createdAt.toIso8601String(),
    'history': history,
  };

  factory FocusEntry.fromJson(Map<String, dynamic> json) {
    return FocusEntry(
      id: json['id'] as String,
      title: json['title'] as String,
      category: json['category'] as String,
      state: json['state'] as String,
      note: json['note'] as String,
      createdAt: DateTime.parse(json['createdAt'] as String),
      history: (json['history'] as List<dynamic>).cast<String>(),
    );
  }
}

class FocusStore extends ChangeNotifier {
  FocusStore() {
    _load();
  }

  final List<FocusEntry> _entries = <FocusEntry>[];
  bool _loaded = false;
  String _selectedCategory = AppConstants.categories.first;

  List<FocusEntry> get entries => List.unmodifiable(_entries);
  bool get loaded => _loaded;
  String get selectedCategory => _selectedCategory;
  FocusEntry? get selectedEntry => _entries.isEmpty ? null : _entries.first;
  int get totalCount => _entries.length;
  int get completedCount =>
      _entries.where((entry) => entry.state == 'Complete').length;
  int get riskCount =>
      _entries.where((entry) => entry.state == 'At Risk').length;
  double get completionRatio =>
      totalCount == 0 ? 0 : completedCount / totalCount;
  double get progressRatio =>
      totalCount == 0 ? 0.25 : (completedCount + 0.5) / (totalCount + 1);
  String get nextAction => selectedEntry == null
      ? 'Capture your first field pulse to define today\'s focus.'
      : selectedEntry!.state == 'Complete'
      ? 'Review another pulse or export the finished record.'
      : 'Advance "${selectedEntry!.title}" toward completion.';

  void selectCategory(String category) {
    if (AppConstants.categories.contains(category)) {
      _selectedCategory = category;
      notifyListeners();
    }
  }

  Future<void> addEntry(String rawTitle, String note) async {
    final title = rawTitle.trim();
    final cleanedNote = note.trim();
    if (title.isEmpty) {
      return;
    }
    final now = DateTime.now();
    _entries.insert(
      0,
      FocusEntry(
        id: now.microsecondsSinceEpoch.toString(),
        title: title,
        category: _selectedCategory,
        state: 'Queued',
        note: cleanedNote.isEmpty
            ? 'Captured quickly; ready for review.'
            : cleanedNote,
        createdAt: now,
        history: <String>[
          'Captured as $_selectedCategory at ${_formatTime(now)}',
        ],
      ),
    );
    await _save();
    notifyListeners();
  }

  Future<void> updateSelected({String? state, String? note}) async {
    if (_entries.isEmpty) {
      return;
    }
    final current = _entries.first;
    final now = DateTime.now();
    final nextState = state ?? current.state;
    final nextNote = note?.trim().isEmpty ?? true ? current.note : note!.trim();
    final history = <String>[
      'Updated to $nextState at ${_formatTime(now)}',
      ...current.history,
    ];
    _entries[0] = current.copyWith(
      state: nextState,
      note: nextNote,
      history: history,
    );
    await _save();
    notifyListeners();
  }

  Future<String> exportJson() async {
    final encoded = jsonEncode(
      _entries.map((entry) => entry.toJson()).toList(),
    );
    return encoded;
  }

  Future<void> clearCompleted() async {
    _entries.removeWhere((entry) => entry.state == 'Complete');
    await _save();
    notifyListeners();
  }

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(AppConstants.storageKey);
    if (raw != null && raw.isNotEmpty) {
      final decoded = jsonDecode(raw) as List<dynamic>;
      _entries
        ..clear()
        ..addAll(
          decoded.map(
            (item) => FocusEntry.fromJson(item as Map<String, dynamic>),
          ),
        );
    }
    _loaded = true;
    notifyListeners();
  }

  Future<void> _save() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(
      AppConstants.storageKey,
      jsonEncode(_entries.map((entry) => entry.toJson()).toList()),
    );
  }

  String _formatTime(DateTime value) {
    final hour = value.hour.toString().padLeft(2, '0');
    final minute = value.minute.toString().padLeft(2, '0');
    return '$hour:$minute';
  }
}
