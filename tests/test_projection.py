"""Projection horizons preserve evidence while branching pending outcomes."""
from copy import deepcopy
from itertools import product
import unittest

from app.pairing import DEFAULT_RULES, normalize_rules
from app.projection import analyze_projection, recommended_target_round


def live_event():
    event = {"name": "Projection fixture", "section": "Open", "rounds": 4, "completedRounds": 1,
        "sourceSettings": {"schedulePolicy": "single"}, "players": [
            {"id": identifier, "name": identifier.upper(), "rating": 2000-index*100,
             "pairingNumber": index+1, "active": True, "results": []} for index, identifier in enumerate("abcd")]}
    players = {p["id"]: p for p in event["players"]}
    inverse = {"W": "L", "D": "D", "L": "W", "UNPLAYED": "UNPLAYED"}
    for rnd, white, black, code in ((1,"a","b","D"),(1,"c","d","D"),(2,"a","c","UNPLAYED"),(2,"b","d","UNPLAYED")):
        for identifier, opponent, color, result in ((white,black,"W",code),(black,white,"B",inverse[code])):
            players[identifier]["results"].append({"round": rnd, "opponentId": opponent, "color": color,
                "result": result, "played": result != "UNPLAYED"})
    return event


def fixed_settings():
    return {"ruleKnowledge": {key: "known" for key in DEFAULT_RULES},
            "includeMissingResults": True, "maxScenarios": 9, "budgetMillis": 5000}


RULES = normalize_rules({"profile": "us-chess", "firstRoundColor": "W", "candidateCount": 5, "searchMillis": 500})


class ProjectionTests(unittest.TestCase):
    def test_pending_round_defaults_to_r3_and_branches_without_mutation(self):
        actual = live_event()
        before = deepcopy(actual)
        self.assertEqual(recommended_target_round(actual), 3)
        result = analyze_projection(actual, RULES, settings=fixed_settings())
        self.assertEqual(result["targetRound"], 3)
        self.assertEqual(result["projection"], {"actualCompletedRounds":1,"analysisThroughRound":2,"targetRound":3,"provisional":True})
        self.assertEqual(result["factors"]["missingResults"]["pendingGames"], 2)
        self.assertEqual(result["factors"]["missingResults"]["outcomeCombinations"], 9)
        self.assertEqual(result["scenarios"]["evaluated"], 9)
        self.assertGreater(result["scenarios"]["usable"], 0)
        combinations = {tuple(game["result"] for game in detail["results"]) for detail in result["scenarioDetails"]}
        self.assertEqual(combinations, set(product(("W","D","L"), repeat=2)))
        self.assertEqual(actual, before)

    def test_future_results_do_not_affect_r3_projection(self):
        actual, future = live_event(), live_event()
        for identifier, opponent, color, code in (("a","d","B","W"),("d","a","W","L"),("b","c","B","D"),("c","b","W","D")):
            next(p for p in future["players"] if p["id"]==identifier)["results"].append(
                {"round":3,"opponentId":opponent,"color":color,"result":code,"played":True})
        before = deepcopy(future)
        first = analyze_projection(actual, RULES, target_round=3, settings=fixed_settings())
        second = analyze_projection(future, RULES, target_round=3, settings=fixed_settings())
        for key in ("players","scenarioDetails","scenarios"):
            self.assertEqual(first[key], second[key])
        self.assertEqual(future, before)

    def test_no_upcoming_assignments_uses_ordinary_next_round(self):
        actual = live_event()
        for player in actual["players"]:
            player["results"] = [r for r in player["results"] if r["round"]==1]
        before = deepcopy(actual)
        self.assertEqual(recommended_target_round(actual), 2)
        result = analyze_projection(actual, RULES, settings=fixed_settings())
        self.assertEqual(result["targetRound"], 2)
        self.assertEqual(result["factors"]["missingResults"]["pendingGames"], 0)
        self.assertEqual(result["scenarios"]["total"], 1)
        self.assertEqual(actual, before)

    def test_missing_or_inconsistent_pending_history_is_rejected(self):
        for defect in ("missing-record","wrong-color","missing-round"):
            with self.subTest(defect=defect):
                actual = live_event()
                if defect=="missing-record":
                    actual["players"][3]["results"] = [r for r in actual["players"][3]["results"] if r["round"]!=2]
                elif defect=="wrong-color":
                    actual["players"][2]["results"][1]["color"] = "W"
                else:
                    for player in actual["players"]:
                        player["results"] = [r for r in player["results"] if r["round"]!=2]
                before = deepcopy(actual)
                with self.assertRaises(ValueError):
                    analyze_projection(actual, RULES, target_round=3, settings=fixed_settings())
                self.assertEqual(actual, before)

    def test_skipped_previous_or_boolean_target_is_rejected(self):
        for target in (1,4,True):
            with self.subTest(target=target), self.assertRaises(ValueError):
                analyze_projection(live_event(), RULES, target_round=target, settings=fixed_settings())
