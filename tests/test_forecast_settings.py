"""Hypothesis validation and request-local calculation limits."""
from copy import deepcopy
import time
import unittest

from app.execution import deadline, execution_budget, remaining_timeout
from app.forecast_settings import forecast_fingerprint, normalize_forecast_settings
from app.pairing import DEFAULT_RULES, forecast


class ForecastSettingsTests(unittest.TestCase):
    def test_explicit_hypotheses_roundtrip_without_changing_the_caller(self):
        raw = {"ruleKnowledge": {"firstRoundColor": "assumed", "usColorMethod": "known"},
               "ruleAlternatives": {"firstRoundColor": ["W", "B", "W"]}}
        before = deepcopy(raw)
        settings = normalize_forecast_settings(raw)
        self.assertEqual(raw, before)
        self.assertEqual(settings["ruleAlternatives"]["firstRoundColor"], ["W", "B"])
        self.assertTrue(settings["includeMissingResults"])
        self.assertEqual(settings["maxScenarios"], 48)

    def test_invalid_or_unbounded_hypotheses_are_rejected(self):
        for raw in ({"maxScenarios": True}, {"maxScenarios": 97}, {"budgetMillis": 10001},
                    {"includeMissingResults": "yes"}, {"unknown": True},
                    {"ruleKnowledge": {"typo": "known"}}, {"ruleKnowledge": {"profile": "certain"}},
                    {"ruleAlternatives": {"firstRoundColor": ["unknown"]}},
                    {"ruleAlternatives": {"searchMillis": [100, 500]}},
                    {"ruleAlternatives": {"profile": ["fide-constraints"]}}):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                normalize_forecast_settings(raw)

    def test_fingerprint_includes_rule_knowledge_and_previous_results(self):
        event = {"players": [], "forecastSettings": {"ruleKnowledge": {"firstRoundColor": "known"}}}
        before = forecast_fingerprint(event, DEFAULT_RULES)
        event["forecastSettings"]["ruleKnowledge"]["firstRoundColor"] = "assumed"
        self.assertNotEqual(before, forecast_fingerprint(event, DEFAULT_RULES))

    def test_nested_execution_deadlines_restore_and_never_expand_the_parent(self):
        self.assertIsNone(deadline())
        with execution_budget(.5):
            outer = deadline()
            with execution_budget(10):
                self.assertEqual(deadline(), outer)
                self.assertLessEqual(remaining_timeout(5), .5)
            self.assertEqual(deadline(), outer)
        self.assertIsNone(deadline())

    def test_us_engine_honors_an_expired_request_deadline(self):
        event = {"name": "Deadline Open", "rounds": 5, "completedRounds": 0,
                 "players": [{"id": str(i), "name": f"P{i}", "rating": 2000-i, "results": []} for i in range(20)]}
        with execution_budget(-1):
            result = forecast(event, DEFAULT_RULES)
        self.assertFalse(result["stats"]["exhaustive"])
        self.assertFalse(result["stats"].get("candidateQuotaReached", False))


if __name__ == "__main__":
    unittest.main()
