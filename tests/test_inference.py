"""Historical inference uses assignment observations without round-result lookahead."""
from copy import deepcopy
import hashlib
import json
import time
import unittest

from app.dutch import availability
from app.inference import infer_settings
from app.pairing import forecast, normalize_rules


def event(count=4):
    return {"name": "Independent inference fixture", "section": "Open", "rounds": 5, "completedRounds": 0,
            "players": [{"id": str(i), "name": "Player " + str(i), "pairingNumber": i, "rating": 2200 - i * 70, "active": True, "results": []} for i in range(1, count + 1)], "warnings": []}


def add_game(source, rnd, white, black, outcome="D", colors=True):
    by_id = {p["id"]: p for p in source["players"]}
    for identifier, opponent, color, result in ((str(white), str(black), "W", outcome), (str(black), str(white), "B", {"W": "L", "D": "D", "L": "W", "UNPLAYED": "UNPLAYED"}[outcome])):
        by_id[identifier]["results"].append({"round": rnd, "opponentId": opponent, "color": color if colors else None, "result": result, "played": result != "UNPLAYED"})
    source["completedRounds"] = max(source["completedRounds"], rnd)


def evidence(two_rounds=False, colors=True):
    source = event()
    add_game(source, 1, 1, 3, "W", colors)
    add_game(source, 1, 4, 2, "L", colors)
    if two_rounds:
        add_game(source, 2, 1, 2, "D", colors)
        add_game(source, 2, 3, 4, "D", colors)
    return source


def prediction(source, pairs=None):
    by_id = {p["id"]: p for p in source["players"]}
    pairs = pairs or [("1", "3"), ("4", "2")]
    return {"status": "ok", "pairings": [{"board": index, "white": by_id[a], "black": by_id[b]} for index, (a, b) in enumerate(pairs, 1)], "bye": None, "candidates": [], "stats": {"exhaustive": True},
            "inputHash": hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()}


class InferenceTests(unittest.TestCase):
    def test_us_history_fit_retains_ties_and_source_unchanged(self):
        source, rules = event(6), normalize_rules({"profile": "us-chess", "firstRoundColor": "B"})
        for rnd in (1, 2):
            outcome = forecast(source, rules)
            self.assertEqual(outcome["status"], "ok", outcome.get("issues"))
            for board in outcome["pairings"]:
                add_game(source, rnd, board["white"]["id"], board["black"]["id"])
        before = deepcopy(source)
        inferred = infer_settings(source, {"profile": "us-chess"}, settings={"maxRounds": 2})
        self.assertEqual(source, before)
        self.assertEqual(inferred["roundsUsed"], [1, 2])
        top = [c for c in inferred["candidates"] if c["rank"] == 1]
        self.assertTrue(top)
        self.assertTrue(all(c["rules"]["firstRoundColor"] == "B" for c in top))
        self.assertTrue(all(c["metrics"]["opponentAgreementPercent"] == 100 for c in top))
        self.assertTrue(all(c["metrics"]["colorAgreementPercent"] == 100 for c in top))
        self.assertGreater(len(top), 1, "unidentifiable method ties must survive")

    def test_observed_outcomes_future_results_reentries_flags_and_totals_do_not_enter_round_one(self):
        source = evidence()
        calls = []
        def capture(view, rules):
            calls.append(deepcopy(view))
            return prediction(view)
        base = infer_settings(source, {"profile": "us-chess"}, settings={"maxRounds": 1}, forecast_fn=capture)
        baseline = deepcopy(calls)
        altered = evidence()
        for p in altered["players"]:
            p.update(active=False, withdrawnAfterRound=4, reportedScore=99, sourceReportedScore=99, score=99, pairingScore=99, prizeContender=True)
            p["results"][0]["result"] = "D"
            p["results"].append({"round": 5, "opponentId": None, "color": None, "result": "ZERO", "played": False})
        altered["players"].append({"id": "later", "name": "Later reset", "rating": 2600, "pairingNumber": 5, "entryRound": 3, "reentryOf": "1", "results": []})
        calls.clear()
        changed = infer_settings(altered, {"profile": "us-chess"}, settings={"maxRounds": 1}, forecast_fn=capture)
        self.assertEqual(calls, baseline)
        self.assertEqual([c["id"] for c in base["candidates"]], [c["id"] for c in changed["candidates"]])
        self.assertTrue(all(not p["results"] for view in calls for p in view["players"]))
        self.assertTrue(all("reportedScore" not in p and "prizeContender" not in p for view in calls for p in view["players"]))

    def test_round_two_uses_only_round_one_results(self):
        source, seen = evidence(two_rounds=True), []
        def capture(view, rules):
            seen.append(deepcopy(view))
            return prediction(view)
        infer_settings(source, {"profile": "us-chess"}, settings={"maxRounds": 2}, forecast_fn=capture)
        self.assertTrue(any(view["completedRounds"] == 1 for view in seen))
        self.assertTrue(all(record["round"] < view["completedRounds"] + 1 for view in seen for p in view["players"] for record in p["results"]))
        self.assertTrue(all(all(r["result"] in {"W", "L"} for p in view["players"] for r in p["results"]) for view in seen if view["completedRounds"] == 1))

    def test_missing_colors_use_opponent_only_denominators(self):
        inferred = infer_settings(evidence(colors=False), {"profile": "us-chess"}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual(inferred["candidates"][0]["metrics"]["opponentComparable"], 2)
        self.assertEqual(inferred["candidates"][0]["metrics"]["colorComparable"], 0)
        self.assertIsNone(inferred["candidates"][0]["metrics"]["colorAgreementPercent"])
        self.assertEqual({c["rank"] for c in inferred["candidates"]}, {1})

    def test_blocked_hypotheses_are_retained(self):
        def predict(view, rules):
            return {"status": "blocked", "issues": ["Unsupported inputs"]} if rules["firstRoundColor"] == "B" else prediction(view)
        inferred = infer_settings(evidence(), {"profile": "us-chess"}, forecast_fn=predict)
        self.assertEqual(inferred["status"], "partial")
        self.assertEqual(len(inferred["candidates"]), 8)
        self.assertEqual(sum(c["status"] == "blocked" for c in inferred["candidates"]), 4)
        self.assertEqual(inferred["limits"]["hypothesesAssessed"], 8)

    def test_evidence_coverage_precedes_perfect_tiny_denominator(self):
        def predict(view, rules):
            if rules["firstRoundColor"] == "W":
                return prediction(view) if view["completedRounds"] == 0 else {"status": "blocked", "issues": ["Missing history"]}
            return prediction(view, [("1", "2"), ("3", "4")])
        inferred = infer_settings(evidence(two_rounds=True), {"profile": "us-chess"}, forecast_fn=predict)
        top = inferred["candidates"][0]
        self.assertEqual(top["rules"]["firstRoundColor"], "B")
        self.assertEqual(top["roundsAssessed"], 2)
        self.assertEqual(top["metrics"]["opponentAgreementPercent"], 50)
        partial = next(c for c in inferred["candidates"] if c["rules"]["firstRoundColor"] == "W")
        self.assertEqual(partial["metrics"]["opponentAgreementPercent"], 100)
        self.assertGreater(partial["rank"], top["rank"])

    def test_no_retrospective_best_alternative_is_graded(self):
        def predict(view, rules):
            outcome = prediction(view, [("1", "2"), ("3", "4")])
            outcome["candidates"] = [{"pairings": prediction(view)["pairings"]}]
            return outcome
        inferred = infer_settings(evidence(), {"profile": "us-chess"}, forecast_fn=predict)
        self.assertEqual(inferred["candidates"][0]["metrics"]["opponentMatched"], 0)
        self.assertEqual(inferred["candidates"][0]["metrics"]["colorComparable"], 0)

    def test_hypothesis_limit_retains_unassessed_entries(self):
        inferred = infer_settings(evidence(), {"profile": "us-chess"}, settings={"maxHypotheses": 1}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual(inferred["limits"]["hypothesesAssessed"], 1)
        self.assertEqual(len(inferred["candidates"]), 8)
        self.assertEqual(sum(c["status"] == "unassessed" for c in inferred["candidates"]), 7)
        self.assertFalse(inferred["limits"]["complete"])

    def test_shared_time_budget_retains_unassessed_entries(self):
        def slow(view, rules):
            time.sleep(.03)
            return prediction(view)
        inferred = infer_settings(evidence(), {"profile": "us-chess"}, settings={"budgetMillis": 100}, forecast_fn=slow)
        self.assertLess(inferred["limits"]["hypothesesAssessed"], 8)
        self.assertTrue(any(c["status"] == "unassessed" for c in inferred["candidates"]))
        self.assertLess(inferred["limits"]["elapsedMillis"], 500)

    def test_unresolved_earlier_history_is_not_invented(self):
        source = event()
        add_game(source, 2, 1, 2)
        add_game(source, 2, 3, 4)
        inferred = infer_settings(source, {"profile": "us-chess"}, settings={"maxRounds": 2})
        self.assertEqual(inferred["status"], "unavailable")
        self.assertTrue(all(c["status"] == "blocked" for c in inferred["candidates"]))
        self.assertTrue(any("missing" in issue for c in inferred["candidates"] for issue in c["issues"]))

    def test_confirmed_settings_stay_fixed(self):
        inferred = infer_settings(evidence(), {"profile": "us-chess"}, settings={"ruleKnowledge": {"firstRoundColor": "known", "usColorMethod": "known", "usTranspositionStyle": "known"}}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual(len(inferred["candidates"]), 1)

    def test_empty_assignment_evidence_does_not_call_engine(self):
        def forbidden(*args):
            self.fail("Engine must not run without observed assignments")
        inferred = infer_settings(event(), {"profile": "us-chess"}, forecast_fn=forbidden)
        self.assertEqual(inferred["status"], "unavailable")
        self.assertEqual(inferred["roundsUsed"], [])
        self.assertTrue(all(c["rank"] is None for c in inferred["candidates"]))

    def test_baku_needs_known_round_count_and_original_tpns(self):
        source = evidence()
        source["tracking"] = {"enabled": True, "profile": "fide-dutch", "roundsKnown": False}
        inferred = infer_settings(source, {"profile": "fide-dutch"}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual({c["acceleration"] for c in inferred["candidates"]}, {"none"})
        self.assertTrue(any("Baku" in note for note in inferred["assumptions"]))
        source["tracking"]["roundsKnown"] = True
        source["players"][1].pop("pairingNumber")
        inferred = infer_settings(source, {"profile": "fide-dutch"}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual({c["acceleration"] for c in inferred["candidates"]}, {"none"})

    def test_declared_manual_points_are_retained_and_never_guessed(self):
        source, views = evidence(), []
        source["players"][0]["virtualPoints"] = [{"round": 1, "points": 1}, {"round": 4, "points": 2}]
        def predict(view, rules):
            views.append(deepcopy(view))
            return prediction(view)
        inferred = infer_settings(source, {"profile": "fide-dutch"}, settings={"maxRounds": 1}, forecast_fn=predict)
        self.assertEqual({c["acceleration"] for c in inferred["candidates"]}, {"manual"})
        self.assertEqual(views[0]["players"][0]["virtualPoints"], [{"round": 1, "points": 1}])

    @unittest.skipUnless(availability()["available"], "Pinned native Dutch engine unavailable")
    def test_real_native_baku_fit_beats_ordinary_when_assignments_distinguish_it(self):
        source = event(8)
        source["acceleration"] = "baku"
        rules = normalize_rules({"profile": "fide-dutch"})
        for rnd in (1, 2):
            outcome = forecast(source, rules)
            self.assertEqual(outcome["status"], "ok", outcome.get("issues"))
            for board in outcome["pairings"]:
                add_game(source, rnd, board["white"]["id"], board["black"]["id"])
        source.pop("acceleration")
        inferred = infer_settings(source, rules, settings={"maxRounds": 2})
        top = inferred["candidates"][0]
        self.assertEqual(top["status"], "complete", top["issues"])
        self.assertEqual(top["acceleration"], "baku")
        self.assertEqual(top["metrics"]["opponentAgreementPercent"], 100)
        ordinary = [c for c in inferred["candidates"] if c["acceleration"] == "none"]
        self.assertTrue(all(c["metrics"]["opponentMatched"] < top["metrics"]["opponentMatched"] for c in ordinary))

    def test_future_source_assignments_beyond_reviewed_cutoff_cannot_be_used(self):
        source, calls = evidence(two_rounds=True), []
        source["completedRounds"] = 1
        def capture(view, rules):
            calls.append(deepcopy(view))
            return prediction(view)
        inferred = infer_settings(source, {"profile": "us-chess"}, forecast_fn=capture)
        self.assertEqual(inferred["roundsUsed"], [1])
        self.assertTrue(all(view["completedRounds"] == 0 for view in calls))
        baseline = deepcopy(calls)
        changed = deepcopy(source)
        for player in changed["players"]:
            player["results"] = [record for record in player["results"] if record["round"] == 1]
        add_game(changed, 3, 1, 4, "W")
        add_game(changed, 3, 2, 3, "L")
        changed["completedRounds"] = 1
        calls.clear()
        second = infer_settings(changed, {"profile": "us-chess"}, forecast_fn=capture)
        self.assertEqual(second["roundsUsed"], [1])
        self.assertEqual(calls, baseline)

    def test_saved_confirmations_are_used_when_api_settings_are_empty(self):
        source = evidence()
        source["forecastSettings"] = {"ruleKnowledge": {"firstRoundColor": "known", "usColorMethod": "known", "usTranspositionStyle": "known"}}
        inferred = infer_settings(source, {"profile": "us-chess"}, settings={}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual(len(inferred["candidates"]), 1)
        override = infer_settings(source, {"profile": "us-chess"}, settings={"ruleKnowledge": {"usTranspositionStyle": "assumed"}}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual(len(override["candidates"]), 2)

    def test_saved_acceleration_confirmation_can_be_explicitly_reopened(self):
        source = evidence()
        source["tracking"] = {"enabled": True, "profile": "fide-dutch", "roundsKnown": True, "acceleration": "none"}
        source["forecastSettings"] = {"eventKnowledge": {"acceleration": "known"}}
        confirmed = infer_settings(source, {"profile": "fide-dutch"}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual({candidate["acceleration"] for candidate in confirmed["candidates"]}, {"none"})
        reopened = infer_settings(source, {"profile": "fide-dutch"}, settings={"eventKnowledge": {"acceleration": "assumed"}}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual({candidate["acceleration"] for candidate in reopened["candidates"]}, {"none", "baku"})

    def test_future_reentry_does_not_change_native_hypothesis_universe(self):
        source = evidence()
        before = infer_settings(source, {"profile": "fide-dutch"}, settings={"maxRounds": 1}, forecast_fn=lambda view, _: prediction(view))
        source["players"].append({"id": "late-reset", "name": "Future reset", "rating": 2600, "pairingNumber": 5, "entryRound": 4, "reentryOf": "1", "results": []})
        after = infer_settings(source, {"profile": "fide-dutch"}, settings={"maxRounds": 1}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual([c["id"] for c in before["candidates"]], [c["id"] for c in after["candidates"]])
        self.assertEqual([c["metrics"] for c in before["candidates"]], [c["metrics"] for c in after["candidates"]])

    def test_custom_acceleration_is_not_silently_replaced(self):
        source = evidence()
        source["acceleration"] = {"method": "baku", "customOverride": 3}
        def forbidden(*args):
            self.fail("Unsupported acceleration must not be silently simplified")
        inferred = infer_settings(source, {"profile": "fide-dutch"}, forecast_fn=forbidden)
        self.assertEqual(inferred["status"], "unavailable")
        self.assertEqual(inferred["candidates"], [])
        self.assertTrue(any("Custom acceleration" in note for note in inferred["assumptions"]))

    def test_unknown_availability_records_are_excluded_from_fit(self):
        source = evidence()
        source["players"][0]["results"][0]["availabilityUnknown"] = True
        inferred = infer_settings(source, {"profile": "us-chess"}, forecast_fn=lambda view, _: prediction(view))
        self.assertEqual(inferred["candidates"][0]["metrics"]["opponentComparable"], 1)
        self.assertTrue(inferred["observed"][0]["excluded"])

    def test_known_baku_is_not_replaced_by_none_for_a_us_hypothesis(self):
        source = evidence()
        source["acceleration"] = "baku"
        source["forecastSettings"] = {"eventKnowledge": {"acceleration": "known"}}
        def forbidden(*args):
            self.fail("Unsupported known Baku/US combination must remain blocked")
        inferred = infer_settings(source, {"profile": "us-chess"}, settings={"profiles": ["us-chess"]}, forecast_fn=forbidden)
        self.assertEqual({c["acceleration"] for c in inferred["candidates"]}, {"baku"})
        self.assertTrue(all(c["status"] == "blocked" for c in inferred["candidates"]))
        self.assertEqual(inferred["status"], "unavailable")
        self.assertTrue(any("native FIDE" in issue for c in inferred["candidates"] for issue in c["issues"]))

    def test_selected_baku_missing_prerequisites_remains_a_blocked_baku_case(self):
        for confirmed in (False, True):
            for missing in ("rounds", "tpns"):
                with self.subTest(confirmed=confirmed, missing=missing):
                    source = evidence()
                    source["acceleration"] = "baku"
                    source["tracking"] = {"enabled": True, "profile": "fide-dutch", "roundsKnown": missing != "rounds", "acceleration": "unknown"}
                    if missing == "tpns":
                        source["players"][0].pop("pairingNumber")
                    if confirmed:
                        source["forecastSettings"] = {"eventKnowledge": {"acceleration": "known"}}
                    def forbidden(*args):
                        self.fail("Missing Baku prerequisites must not trigger an ordinary substitute")
                    inferred = infer_settings(source, {"profile": "fide-dutch"}, forecast_fn=forbidden)
                    self.assertEqual({c["acceleration"] for c in inferred["candidates"]}, {"baku"})
                    self.assertTrue(all(c["status"] == "blocked" for c in inferred["candidates"]))
                    self.assertTrue(all(c["inputIssues"] for c in inferred["candidates"]))
                    self.assertEqual(inferred["status"], "unavailable")

    def test_known_baku_cannot_silently_remove_conflicting_manual_points(self):
        source = evidence()
        source["acceleration"] = "baku"
        source["forecastSettings"] = {"eventKnowledge": {"acceleration": "known"}}
        source["players"][0]["virtualPoints"] = [{"round": 1, "points": 1}]
        def forbidden(*args):
            self.fail("A conflicting known Baku/manual setup must remain blocked")
        inferred = infer_settings(source, {"profile": "fide-dutch"}, forecast_fn=forbidden)
        self.assertEqual({c["acceleration"] for c in inferred["candidates"]}, {"baku"})
        self.assertTrue(all(c["status"] == "blocked" for c in inferred["candidates"]))

    def test_announced_manual_configuration_retains_its_declared_points(self):
        source, views = evidence(), []
        source["tracking"] = {"enabled": True, "profile": "us-chess", "acceleration": "manual", "roundsKnown": True}
        source["players"][0]["virtualPoints"] = [{"round": 1, "points": 1}]
        def capture(view, rules):
            views.append(deepcopy(view))
            return prediction(view)
        inferred = infer_settings(source, {"profile": "us-chess"}, forecast_fn=capture)
        self.assertEqual({candidate["acceleration"] for candidate in inferred["candidates"]}, {"manual"})
        self.assertTrue(all(candidate["status"] == "complete" for candidate in inferred["candidates"]))
        self.assertEqual(views[0]["players"][0]["virtualPoints"], [{"round": 1, "points": 1}])

    def test_invalid_settings_are_rejected(self):
        for settings in ({"maxRounds": 6}, {"budgetMillis": 9000}, {"maxHypotheses": 0}, {"profiles": ["round-robin"]}, {"ruleKnowledge": {"firstRoundColor": "maybe"}}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                infer_settings(evidence(), {"profile": "us-chess"}, settings=settings)


if __name__ == "__main__":
    unittest.main()
