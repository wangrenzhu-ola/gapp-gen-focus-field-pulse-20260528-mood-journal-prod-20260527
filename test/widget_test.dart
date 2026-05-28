import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:focus_field_pulse/app/app.dart';

void main() {
  testWidgets('renders focus pulse shell and quick add flow', (
    WidgetTester tester,
  ) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});

    await tester.pumpWidget(const FocusFieldPulseApp());
    await tester.pump(const Duration(milliseconds: 350));

    expect(find.text('Focus Field Pulse'), findsWidgets);
    expect(find.text('Selected concept'), findsOneWidget);
    expect(find.text('Next action'), findsOneWidget);

    await tester.tap(find.text('Quick add').last);
    await tester.pump(const Duration(milliseconds: 350));

    expect(find.text('Quick Add'), findsOneWidget);
    expect(find.text('Category chips'), findsOneWidget);
    expect(find.text('Save field pulse'), findsOneWidget);
  });
}
