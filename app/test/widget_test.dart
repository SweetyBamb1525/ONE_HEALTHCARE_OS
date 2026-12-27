import 'package:app/main.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('login screen renders', (WidgetTester tester) async {
    await tester.pumpWidget(const OhosApp());
    expect(find.text('ONE HEALTHCARE OS'), findsOneWidget);
    expect(find.text('Sign in'), findsOneWidget);
  });
}
