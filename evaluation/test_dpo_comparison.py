import unittest

from dpo_comparison import preference_accuracy


class DpoComparisonTests(unittest.TestCase):
    def test_preference_accuracy(self):
        results = [
            {"chosen_log_likelihood": -1.0, "rejected_log_likelihood": -2.0},
            {"chosen_log_likelihood": -3.0, "rejected_log_likelihood": -2.0},
        ]
        self.assertEqual(preference_accuracy(results), 50.0)


if __name__ == "__main__":
    unittest.main()
