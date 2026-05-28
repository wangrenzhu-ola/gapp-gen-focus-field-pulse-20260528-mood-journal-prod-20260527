import 'package:flutter/material.dart';

import '../../app/app.dart';
import '../../utils/constants.dart';
import 'widgets/detail_review_widgets.dart';

class DetailReviewScreen extends StatefulWidget {
  const DetailReviewScreen({super.key});

  @override
  State<DetailReviewScreen> createState() => _DetailReviewScreenState();
}

class _DetailReviewScreenState extends State<DetailReviewScreen> {
  final _noteController = TextEditingController();
  String? _loadedEntryId;

  @override
  void dispose() {
    _noteController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final store = FocusStoreScope.of(context);
    final entry = store.selectedEntry;
    if (entry?.id != _loadedEntryId) {
      _loadedEntryId = entry?.id;
      _noteController.text = entry?.note ?? '';
    }
    return SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(AppConstants.spacingMd),
        children: <Widget>[
          Text(
            'Detail Review',
            style: Theme.of(context).textTheme.headlineMedium,
          ),
          const SizedBox(height: AppConstants.spacingSm),
          const Text('Refine notes, state, and history for the latest pulse.'),
          const SizedBox(height: AppConstants.spacingLg),
          NotesPanel(entry: entry, controller: _noteController),
          const SizedBox(height: AppConstants.spacingLg),
          Text('State', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: AppConstants.spacingSm),
          StateSelector(
            currentState: entry?.state ?? 'Queued',
            onChanged: (state) async {
              await store.updateSelected(
                state: state,
                note: _noteController.text,
              );
              if (!context.mounted) return;
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(content: Text('State updated to $state.')),
              );
            },
          ),
          const SizedBox(height: AppConstants.spacingLg),
          ElevatedButton.icon(
            onPressed: entry == null
                ? null
                : () => store.updateSelected(note: _noteController.text),
            icon: const Icon(Icons.check_circle_outline),
            label: const Text('Save review note'),
          ),
          const SizedBox(height: AppConstants.spacingMd),
          HistoryList(history: entry?.history ?? const <String>[]),
        ],
      ),
    );
  }
}
