import 'package:flutter/material.dart';

class AppRoutes {
  static const home = '/';
  static const quickAdd = '/quick-add';
  static const detailReview = '/detail-review';
  static const insights = '/insights';
  static const exportSettings = '/export-settings';

  static const all = <String>[
    home,
    quickAdd,
    detailReview,
    insights,
    exportSettings,
  ];

  static int indexFor(String route) =>
      all.indexOf(route).clamp(0, all.length - 1);

  static String routeForIndex(int index) => all[index.clamp(0, all.length - 1)];

  static void go(BuildContext context, String route) {
    Navigator.of(
      context,
    ).pushNamedAndRemoveUntil(route, (Route<dynamic> item) => false);
  }
}
