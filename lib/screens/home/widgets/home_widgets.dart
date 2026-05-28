import 'package:flutter/material.dart';

import '../../../utils/constants.dart';

class StatusHeroCard extends StatelessWidget {
  const StatusHeroCard({
    required this.entry,
    required this.progress,
    super.key,
  });

  final FocusEntry? entry;
  final double progress;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text('Selected concept', style: theme.textTheme.labelLarge),
            const SizedBox(height: AppConstants.spacingSm),
            Text(
              entry?.title ?? 'Local-first focus pulse',
              style: theme.textTheme.headlineMedium,
            ),
            const SizedBox(height: AppConstants.spacingMd),
            ClipRRect(
              borderRadius: BorderRadius.circular(AppConstants.radius),
              child: LinearProgressIndicator(
                value: progress.clamp(0, 1),
                minHeight: 12,
              ),
            ),
            const SizedBox(height: AppConstants.spacingSm),
            Text(
              '${(progress.clamp(0, 1) * 100).round()}% field readiness',
              style: theme.textTheme.bodyMedium,
            ),
          ],
        ),
      ),
    );
  }
}

class MetricChips extends StatelessWidget {
  const MetricChips({
    required this.total,
    required this.completed,
    required this.risk,
    super.key,
  });

  final int total;
  final int completed;
  final int risk;

  @override
  Widget build(BuildContext context) {
    return Wrap(
      spacing: AppConstants.spacingSm,
      runSpacing: AppConstants.spacingSm,
      children: <Widget>[
        _MetricChip(label: 'Total', value: '$total'),
        _MetricChip(label: 'Complete', value: '$completed'),
        _MetricChip(label: 'Risk flags', value: '$risk'),
      ],
    );
  }
}

class NextActionCard extends StatelessWidget {
  const NextActionCard({
    required this.action,
    required this.onPrimary,
    super.key,
  });

  final String action;
  final VoidCallback onPrimary;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text('Next action', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AppConstants.spacingSm),
            Text(action),
            const SizedBox(height: AppConstants.spacingMd),
            ElevatedButton.icon(
              onPressed: onPrimary,
              icon: const Icon(Icons.bolt_rounded),
              label: const Text('Capture pulse'),
            ),
          ],
        ),
      ),
    );
  }
}

class _MetricChip extends StatelessWidget {
  const _MetricChip({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Chip(
      avatar: CircleAvatar(child: Text(value)),
      label: Text(label),
    );
  }
}
