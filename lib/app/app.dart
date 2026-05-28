import 'package:flutter/material.dart';

import '../screens/detail_review/detail_review_screen.dart';
import '../screens/export_settings/export_settings_screen.dart';
import '../screens/home/home_screen.dart';
import '../screens/insights/insights_screen.dart';
import '../screens/quick_add/quick_add_screen.dart';
import '../utils/constants.dart';
import 'routes.dart';
import 'theme.dart';

class FocusFieldPulseApp extends StatefulWidget {
  const FocusFieldPulseApp({super.key});

  @override
  State<FocusFieldPulseApp> createState() => _FocusFieldPulseAppState();
}

class _FocusFieldPulseAppState extends State<FocusFieldPulseApp> {
  late final FocusStore _store = FocusStore();

  @override
  void dispose() {
    _store.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FocusStoreScope(
      store: _store,
      child: MaterialApp(
        title: AppConstants.appName,
        debugShowCheckedModeBanner: false,
        theme: AppTheme.light(),
        initialRoute: AppRoutes.home,
        onGenerateRoute: (settings) {
          return MaterialPageRoute<void>(
            settings: settings,
            builder: (_) =>
                PulseShell(initialRoute: settings.name ?? AppRoutes.home),
          );
        },
      ),
    );
  }
}

class FocusStoreScope extends InheritedNotifier<FocusStore> {
  const FocusStoreScope({
    required FocusStore store,
    required super.child,
    super.key,
  }) : super(notifier: store);

  static FocusStore of(BuildContext context) {
    final scope = context.dependOnInheritedWidgetOfExactType<FocusStoreScope>();
    assert(scope != null, 'FocusStoreScope is missing');
    return scope!.notifier!;
  }
}

class PulseShell extends StatefulWidget {
  const PulseShell({required this.initialRoute, super.key});

  final String initialRoute;

  @override
  State<PulseShell> createState() => _PulseShellState();
}

class _PulseShellState extends State<PulseShell> {
  late int _index = AppRoutes.indexFor(widget.initialRoute);

  @override
  Widget build(BuildContext context) {
    final screens = <Widget>[
      HomeScreen(onNavigate: _navigateTo),
      QuickAddScreen(onSaved: () => _navigateTo(AppRoutes.home)),
      const DetailReviewScreen(),
      const InsightsScreen(),
      const ExportSettingsScreen(),
    ];
    return Scaffold(
      body: AnimatedSwitcher(
        duration: AppConstants.animationDuration,
        child: KeyedSubtree(key: ValueKey<int>(_index), child: screens[_index]),
      ),
      floatingActionButton: _index == 1
          ? null
          : FloatingActionButton.extended(
              onPressed: () => _navigateTo(AppRoutes.quickAdd),
              icon: const Icon(Icons.add_task_rounded),
              label: const Text('Quick add'),
            ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (value) =>
            _navigateTo(AppRoutes.routeForIndex(value)),
        destinations: const <NavigationDestination>[
          NavigationDestination(
            icon: Icon(Icons.home_outlined),
            selectedIcon: Icon(Icons.home),
            label: 'Home',
          ),
          NavigationDestination(
            icon: Icon(Icons.add_circle_outline),
            selectedIcon: Icon(Icons.add_circle),
            label: 'Add',
          ),
          NavigationDestination(
            icon: Icon(Icons.fact_check_outlined),
            selectedIcon: Icon(Icons.fact_check),
            label: 'Review',
          ),
          NavigationDestination(
            icon: Icon(Icons.insights_outlined),
            selectedIcon: Icon(Icons.insights),
            label: 'Insights',
          ),
          NavigationDestination(
            icon: Icon(Icons.ios_share_outlined),
            selectedIcon: Icon(Icons.ios_share),
            label: 'Export',
          ),
        ],
      ),
    );
  }

  void _navigateTo(String route) {
    setState(() => _index = AppRoutes.indexFor(route));
  }
}
