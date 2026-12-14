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

  // Issue #64: "Beans" was relabelled to make clear green beans are not included.
  test('a saved "Beans" dislike loads as the clarified label', () {
    final prefs = UserPreferences.fromJson({'dislikes': ['Beans', 'Tofu']});
    expect(prefs.dislikes, [beansDislikeLabel, 'Tofu']);
  });

  test('old and new Beans labels together do not duplicate', () {
    final prefs =
        UserPreferences.fromJson({'dislikes': ['Beans', beansDislikeLabel]});
    expect(prefs.dislikes, [beansDislikeLabel]);
  });

  test('the allergy note says to check labels', () {
    expect(allergyLabelNote,
        "Always check product labels. AgriESG suggestions don't replace allergy advice.");
  });
}
