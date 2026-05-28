import 'package:flutter/material.dart';

import '../../app/app.dart';
import '../../utils/constants.dart';
import 'widgets/quick_add_widgets.dart';

class QuickAddScreen extends StatefulWidget {
  const QuickAddScreen({required this.onSaved, super.key});

  final VoidCallback onSaved;

  @override
  State<QuickAddScreen> createState() => _QuickAddScreenState();
}

class _QuickAddScreenState extends State<QuickAddScreen> {
  final _titleController = TextEditingController();
  final _noteController = TextEditingController();

  @override
  void initState() {
    super.initState();
    _titleController.addListener(_refresh);
  }

  @override
  void dispose() {
    _titleController
      ..removeListener(_refresh)
      ..dispose();
    _noteController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final store = FocusStoreScope.of(context);
    final canSave = _titleController.text.trim().isNotEmpty;
    return SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(AppConstants.spacingMd),
        children: <Widget>[
          Text('Quick Add', style: Theme.of(context).textTheme.headlineMedium),
          const SizedBox(height: AppConstants.spacingSm),
          const Text(
            'Capture a pulse in under ten seconds, then refine it during review.',
          ),
          const SizedBox(height: AppConstants.spacingLg),
          PrimaryPulseInput(
            titleController: _titleController,
            noteController: _noteController,
          ),
          const SizedBox(height: AppConstants.spacingLg),
          Text(
            'Category chips',
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: AppConstants.spacingSm),
          CategoryChips(
            selected: store.selectedCategory,
            onSelected: store.selectCategory,
          ),
          const SizedBox(height: AppConstants.spacingLg),
          SavePulseButton(
            canSave: canSave,
            onPressed: () async {
              await store.addEntry(_titleController.text, _noteController.text);
              if (!context.mounted) return;
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(content: Text('Pulse saved locally.')),
              );
              widget.onSaved();
            },
          ),
        ],
      ),
    );
  }

  void _refresh() => setState(() {});
}
