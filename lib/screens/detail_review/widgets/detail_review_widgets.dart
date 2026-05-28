import 'package:flutter/material.dart';

import '../../../utils/constants.dart';

class NotesPanel extends StatelessWidget {
  const NotesPanel({required this.entry, required this.controller, super.key});

  final FocusEntry? entry;
  final TextEditingController controller;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              entry?.title ?? 'No pulse selected',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: AppConstants.spacingMd),
            TextField(
              controller: controller,
              enabled: entry != null,
              minLines: 4,
              maxLines: 6,
              decoration: const InputDecoration(
                labelText: 'Notes',
                border: OutlineInputBorder(),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class StateSelector extends StatelessWidget {
  const StateSelector({
    required this.currentState,
    required this.onChanged,
    super.key,
  });

  final String currentState;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: AppConstants.spacingSm,
      children: AppConstants.states.map((state) {
        return ChoiceChip(
          label: Text(state),
          selected: currentState == state,
          onSelected: (_) => onChanged(state),
        );
      }).toList(),
    );
  }
}

class HistoryList extends StatelessWidget {
  const HistoryList({required this.history, super.key});

  final List<String> history;

  @override
  Widget build(BuildContext context) {
    final entries = history.isEmpty
        ? <String>['History appears after the first saved pulse.']
        : history;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingMd),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text('History', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AppConstants.spacingSm),
            for (final item in entries)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.history_rounded),
                title: Text(item),
              ),
          ],
        ),
      ),
    );
  }
}
