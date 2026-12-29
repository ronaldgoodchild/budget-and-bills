import unittest

import rules


class CategorizeTests(unittest.TestCase):
    def test_specific_phone_rule_precedes_general_utility_rule(self):
        self.assertEqual(rules.categorize("Xfinity Mobile", {}), ("Phone", False))
        self.assertEqual(rules.categorize("Xfinity", {}), ("Utilities", False))

    def test_override_uses_normalized_merchant_and_wins_over_default(self):
        description = "PURCHASE AUTHORIZED ON 01/10 XFINITY MOBILE CARD 0000"
        self.assertEqual(rules.categorize(description, {"XFINITY MOBILE": "Work"}),
                         ("Work", False))

    def test_income_and_unknown_merchant(self):
        self.assertEqual(rules.categorize("Example Payroll", {}), ("Income", True))
        self.assertEqual(rules.categorize("Example Shop", {}), ("Uncategorized", False))
        self.assertEqual(rules.categorize("Example Shop", {"EXAMPLE SHOP": "Income"}),
                         ("Income", True))
