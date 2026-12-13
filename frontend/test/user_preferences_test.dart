import 'package:agriesg/models/user_preferences.dart';
import 'package:flutter_test/flutter_test.dart';

// Issue #55: Low Carb and High Fibre ranked exactly like Balanced, so they
// were removed. Users who saved one on an older build must load as Balanced.
void main() {
  test('only goals the optimiser distinguishes are offered', () {
    expect(NutritionGoal.values.map((g) => g.name), ['balanced', 'highProtein']);
  });

  for (final removed in ['lowCarb', 'highFibre']) {
    test('a saved $removed preference loads as balanced', () {
      final prefs = UserPreferences.fromJson({'nutritionGoal': removed});
      expect(prefs.nutritionGoal, NutritionGoal.balanced);
      expect(prefs.nutritionGoalLabel, 'Balanced');
    });
  }

  test('a saved highProtein preference is kept', () {
    final prefs = UserPreferences.fromJson({'nutritionGoal': 'highProtein'});
    expect(prefs.nutritionGoal, NutritionGoal.highProtein);
  });
}
