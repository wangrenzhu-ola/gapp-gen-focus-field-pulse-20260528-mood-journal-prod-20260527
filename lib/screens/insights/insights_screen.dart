import 'package:flutter/material.dart';

import '../../app/app.dart';
import '../../utils/constants.dart';
import 'widgets/insights_widgets.dart';

class InsightsScreen extends StatelessWidget {
  const InsightsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final store = FocusStoreScope.of(context);
    return SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(AppConstants.spacingMd),
        children: <Widget>[
          Text('Insights', style: Theme.of(context).textTheme.headlineMedium),
          const SizedBox(height: AppConstants.spacingSm),
          const Text(
            'Read back counts, completion, and risk flags from local state.',
          ),
          const SizedBox(height: AppConstants.spacingLg),
          CountsCard(
            total: store.totalCount,
            completed: store.completedCount,
            risk: store.riskCount,
          ),
          const SizedBox(height: AppConstants.spacingMd),
          CompletionGauge(ratio: store.completionRatio),
          const SizedBox(height: AppConstants.spacingMd),
          RiskFlagsList(entries: store.entries),
        ],
      ),
    );
  }
}
