import json
import unittest

from app.pairing import DEFAULT_RULES, normalize_rules
from app.rule_catalog import profile_defaults, rule_catalog, supported_options


class RuleCatalogTests(unittest.TestCase):
    def test_controls_cover_normalized_settings_except_derived_alias(self):
        catalog = rule_catalog()
        self.assertEqual({item["key"] for item in catalog["controls"]}, set(DEFAULT_RULES) - {"avoidSameTeam"})
        self.assertEqual(len(catalog["controls"]), len(set(item["key"] for item in catalog["controls"])))
        json.dumps(catalog, allow_nan=False)
        for profile in catalog["profiles"]:
            self.assertEqual(normalize_rules({"profile": profile, **profile_defaults(profile)})["profile"], profile)

    def test_us_priorities_and_exceptions_are_explicit_without_weights(self):
        profile = rule_catalog()["profiles"]["us-chess"]
        self.assertEqual([item["id"] for item in profile["priorities"]], ["27A1", "27A2", "27A3", "27A4", "27A5"])
        self.assertTrue(all(not item["editable"] for item in profile["priorities"]))
        self.assertIn("exceptions", profile["priorityNote"])
        self.assertNotIn("weights", {item["key"] for item in rule_catalog()["controls"]})
        self.assertEqual(profile["semantics"], "ordered-priorities")

    def test_dutch_criteria_order_and_final_tie_break_are_prescribed(self):
        profile = rule_catalog()["profiles"]["fide-dutch"]
        self.assertEqual([item["id"] for item in profile["priorities"]], ["C" + str(i) for i in range(1, 22)])
        self.assertEqual([item["id"] for item in profile["priorities"] if item["hard"]], ["C1", "C2", "C3"])
        self.assertIn("generation", profile["priorityNote"])
        self.assertIn("prescribed", profile["limitations"][0])
        self.assertEqual(profile_defaults("fide-dutch"), {"pairingOrder": "pairing-number", "candidateCount": 1})

    def test_native_options_exclude_ignored_us_and_soft_team_controls(self):
        controls = {item["key"]: item for item in rule_catalog()["controls"]}
        self.assertNotIn("fide-dutch", controls["usColorMethod"]["profiles"])
        self.assertNotIn("fide-dutch", controls["maxColorImbalance"]["profiles"])
        self.assertNotIn("fide-dutch", controls["candidateCount"]["profiles"])
        self.assertEqual([item["value"] for item in supported_options(controls["teamPolicy"], "fide-dutch")], ["off", "forbid"])
        self.assertEqual(controls["profile"]["defaults"]["fide-dutch"], "fide-dutch")

    def test_execution_budget_does_not_become_rule_uncertainty(self):
        controls = {item["key"]: item for item in rule_catalog()["controls"]}
        for key in ("searchMillis", "maxNodes", "candidateCount"):
            self.assertFalse(controls[key]["scenarioEligible"])
        self.assertEqual(controls["usColorMethod"]["typicalAlternatives"], ["look-ahead", "top-down"])
        self.assertEqual(controls["usColorAlternationLimit"]["default"], 80)
        self.assertEqual(controls["usColorEqualizationLimit"]["default"], 200)
        self.assertFalse(controls["usEqualizationPriority"]["default"])

    def test_metadata_and_defaults_are_independent_copies(self):
        first = rule_catalog()
        first["profiles"]["us-chess"]["priorities"].clear()
        first["controls"][0]["options"].clear()
        self.assertEqual(len(rule_catalog()["profiles"]["us-chess"]["priorities"]), 5)
        self.assertEqual(len(rule_catalog()["controls"][0]["options"]), 3)
        overrides = profile_defaults("fide-dutch")
        overrides["candidateCount"] = 4
        self.assertEqual(profile_defaults("fide-dutch")["candidateCount"], 1)
        with self.assertRaises(ValueError):
            profile_defaults("unknown")
        with self.assertRaises(ValueError):
            rule_catalog("unknown")


if __name__ == "__main__":
    unittest.main()
