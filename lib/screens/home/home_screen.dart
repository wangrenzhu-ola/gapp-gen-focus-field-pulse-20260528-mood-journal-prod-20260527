import 'package:flutter/material.dart';

import '../../app/app.dart';
import '../../app/routes.dart';
import '../../utils/constants.dart';
import 'widgets/home_widgets.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context) {
    final store = FocusStoreScope.of(context);
    return SafeArea(
      child: ListView(
        padding: const EdgeInsets.all(AppConstants.spacingMd),
        children: <Widget>[
          Text(
            'Focus Field Pulse',
            style: Theme.of(context).textTheme.headlineMedium,
          ),
          const SizedBox(height: AppConstants.spacingSm),
          Text(
            'A local workspace for capturing and advancing the next field-ready focus.',
          ),
          const SizedBox(height: AppConstants.spacingLg),
          if (!store.loaded) const LinearProgressIndicator(),
          StatusHeroCard(
            entry: store.selectedEntry,
            progress: store.progressRatio,
          ),
          const SizedBox(height: AppConstants.spacingMd),
          MetricChips(
            total: store.totalCount,
            completed: store.completedCount,
            risk: store.riskCount,
          ),
          const SizedBox(height: AppConstants.spacingMd),
          NextActionCard(
            action: store.nextAction,
            onPrimary: () => onNavigate(AppRoutes.quickAdd),
          ),
        ],
      ),
    );
  }
}
