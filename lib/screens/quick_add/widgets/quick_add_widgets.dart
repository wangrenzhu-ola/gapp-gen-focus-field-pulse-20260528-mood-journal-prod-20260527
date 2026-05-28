import 'package:flutter/material.dart';

import '../../../utils/constants.dart';

class PrimaryPulseInput extends StatelessWidget {
  const PrimaryPulseInput({
    required this.titleController,
    required this.noteController,
    super.key,
  });

  final TextEditingController titleController;
  final TextEditingController noteController;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: <Widget>[
        TextField(
          controller: titleController,
          textInputAction: TextInputAction.next,
          decoration: const InputDecoration(
            labelText: 'Primary input',
            hintText: 'What needs field focus now?',
            prefixIcon: Icon(Icons.edit_note_rounded),
            border: OutlineInputBorder(),
          ),
        ),
        const SizedBox(height: AppConstants.spacingMd),
        TextField(
          controller: noteController,
          minLines: 3,
          maxLines: 5,
          decoration: const InputDecoration(
            labelText: 'Context note',
            hintText: 'Add signal, blockers, or handoff detail',
            prefixIcon: Icon(Icons.notes_rounded),
            border: OutlineInputBorder(),
          ),
        ),
      ],
    );
  }
}

class CategoryChips extends StatelessWidget {
  const CategoryChips({
    required this.selected,
    required this.onSelected,
    super.key,
  });

  final String selected;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: AppConstants.spacingSm,
      children: AppConstants.categories.map((category) {
        return ChoiceChip(
          label: Text(category),
          selected: selected == category,
          onSelected: (_) => onSelected(category),
        );
      }).toList(),
    );
  }
}

class SavePulseButton extends StatelessWidget {
  const SavePulseButton({
    required this.canSave,
    required this.onPressed,
    super.key,
  });

  final bool canSave;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return ElevatedButton.icon(
      onPressed: canSave ? onPressed : null,
      icon: const Icon(Icons.save_alt_rounded),
      label: const Text('Save field pulse'),
    );
  }
}
