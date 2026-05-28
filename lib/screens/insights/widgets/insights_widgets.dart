import 'package:flutter/material.dart';

import '../../../utils/constants.dart';

class CountsCard extends StatelessWidget {
  const CountsCard({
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
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: <Widget>[
            _Count(label: 'Counts', value: total.toString()),
            _Count(label: 'Completion', value: completed.toString()),
            _Count(label: 'Risk flags', value: risk.toString()),
          ],
        ),
      ),
    );
  }
}

class CompletionGauge extends StatelessWidget {
  const CompletionGauge({required this.ratio, super.key});

  final double ratio;

  @override
  Widget build(BuildContext context) {
    final percent = (ratio.clamp(0, 1) * 100).round();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingLg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text('Completion', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AppConstants.spacingMd),
            LinearProgressIndicator(value: ratio.clamp(0, 1), minHeight: 14),
            const SizedBox(height: AppConstants.spacingSm),
            Text('$percent% of locally captured pulses are complete.'),
          ],
        ),
      ),
    );
  }
}

class RiskFlagsList extends StatelessWidget {
  const RiskFlagsList({required this.entries, super.key});

  final List<FocusEntry> entries;

  @override
  Widget build(BuildContext context) {
    final risks = entries.where((entry) => entry.state == 'At Risk').toList();
    final visible = risks.isEmpty ? entries.take(2).toList() : risks;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(AppConstants.spacingMd),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text('Risk flags', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AppConstants.spacingSm),
            if (visible.isEmpty)
              const ListTile(
                leading: Icon(Icons.shield_outlined),
                title: Text('No risk flags yet'),
                subtitle: Text(
                  'Captured pulses will surface here when marked At Risk.',
                ),
              )
            else
              for (final entry in visible)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    entry.state == 'At Risk'
                        ? Icons.warning_amber_rounded
                        : Icons.flag_outlined,
                  ),
                  title: Text(entry.title),
                  subtitle: Text('${entry.category} • ${entry.state}'),
                ),
          ],
        ),
      ),
    );
  }
}

class _Count extends StatelessWidget {
  const _Count({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: <Widget>[
        Text(value, style: Theme.of(context).textTheme.headlineMedium),
        Text(label),
      ],
    );
  }
}
