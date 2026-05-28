import 'package:flutter/material.dart';

import '../../../utils/constants.dart';

class ExportCard extends StatelessWidget {
  const ExportCard({
    required this.exportPreview,
    required this.onExport,
    super.key,
  });

  final String exportPreview;
  final VoidCallback onExport;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text('Export', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AppConstants.spacingSm),
            Text(exportPreview, maxLines: 4, overflow: TextOverflow.ellipsis),
            const SizedBox(height: AppConstants.spacingMd),
            ElevatedButton.icon(
              onPressed: onExport,
              icon: const Icon(Icons.ios_share_rounded),
              label: const Text('Prepare JSON export'),
            ),
          ],
        ),
      ),
    );
  }
}

class PrivacyCard extends StatelessWidget {
  const PrivacyCard({required this.clearCompleted, super.key});

  final VoidCallback clearCompleted;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text('Privacy', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AppConstants.spacingSm),
            const Text(
              'Data stays on this device through local shared preferences until you export or clear it.',
            ),
            const SizedBox(height: AppConstants.spacingMd),
            OutlinedButton.icon(
              onPressed: clearCompleted,
              icon: const Icon(Icons.delete_sweep_outlined),
              label: const Text('Clear completed pulses'),
            ),
          ],
        ),
      ),
    );
  }
}

class LocalFirstNote extends StatelessWidget {
  const LocalFirstNote({super.key});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Icon(
              Icons.lock_outline_rounded,
              color: Theme.of(context).colorScheme.primary,
            ),
            const SizedBox(width: AppConstants.spacingMd),
            const Expanded(
              child: Text(
                'Local-first note: Focus Field Pulse does not call a network API; every action reads and writes local state.',
              ),
            ),
          ],
        ),
      ),
    );
  }
}
