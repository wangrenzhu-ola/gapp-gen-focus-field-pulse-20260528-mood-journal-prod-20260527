import 'package:flutter/material.dart';

import '../../app/app.dart';
import '../../utils/constants.dart';
import 'widgets/export_settings_widgets.dart';

class ExportSettingsScreen extends StatefulWidget {
  const ExportSettingsScreen({super.key});

  @override
  State<ExportSettingsScreen> createState() => _ExportSettingsScreenState();
}

class _ExportSettingsScreenState extends State<ExportSettingsScreen> {
  String _exportPreview =
      'Tap export to generate a serialized JSON handoff from local entries.';

  @override
  Widget build(BuildContext context) {
    final store = FocusStoreScope.of(context);
    return SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(AppConstants.spacingMd),
        children: <Widget>[
          Text(
            'Export Settings',
            style: Theme.of(context).textTheme.headlineMedium,
          ),
          const SizedBox(height: AppConstants.spacingSm),
          const Text('Control export, privacy, and the local-first contract.'),
          const SizedBox(height: AppConstants.spacingLg),
          ExportCard(
            exportPreview: _exportPreview,
            onExport: () async {
              final exported = await store.exportJson();
              setState(
                () => _exportPreview = exported.isEmpty ? '[]' : exported,
              );
              if (!context.mounted) return;
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text('JSON export prepared locally.')),
              );
            },
          ),
          const SizedBox(height: AppConstants.spacingMd),
          PrivacyCard(
            clearCompleted: () async {
              await store.clearCompleted();
              if (!context.mounted) return;
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text('Completed pulses cleared.')),
              );
            },
          ),
          const SizedBox(height: AppConstants.spacingMd),
          const LocalFirstNote(),
        ],
      ),
    );
  }
}
