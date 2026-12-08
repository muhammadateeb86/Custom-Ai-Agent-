import unittest

from solution.router import keyword_baseline


class RouterFallbackTests(unittest.TestCase):
    def test_service_action_phrase_routes_to_hybrid(self):
        self.assertEqual(keyword_baseline("What should service do for AS-004?"), "hybrid")

    def test_manual_explanation_stays_semantic(self):
        self.assertEqual(keyword_baseline("Explain the E42 service manual in plain language."), "semantic")


if __name__ == "__main__":
    unittest.main()
