"""Registration availability and identities survive reviewable onboarding."""
from copy import deepcopy
import unittest

from app.feeds import parse_feed_bytes, parse_feed_rows, preview_feed
from app.follow import new_follow


class RegistrationTableTests(unittest.TestCase):
    def test_schedule_variants_ratings_membership_and_requested_byes(self):
        source = parse_feed_rows([
            ["Player Name", "US Chess ID", "Rating", "Section", "Byes"],
            ["Ada", "12345678", "1800", "Open 3-Day", "1,2, 0pt: 3"],
            ["Ben", "87654321", "Unrated", "Open 4-Day", "4,7"],
        ], registration=True, provider="kingregistration")
        self.assertEqual(source["section"], "Open")
        ada, ben = source["players"]
        self.assertEqual((ada["usChessId"], ada["rating"], ada["schedule"]), ("12345678", 1800, "Open 3-Day"))
        self.assertEqual(ada["scheduledByes"], [{"round": 1, "points": .5}, {"round": 2, "points": .5}, {"round": 3, "points": 0}])
        self.assertEqual(ben["rating"], 0)
        self.assertEqual(source["feed"]["unknownRatingCount"], 1)
        self.assertEqual(source["completedRounds"], 0)
        self.assertTrue(all(not p["results"] and "pairingNumber" not in p for p in source["players"]))

    def test_unrelated_sections_are_never_combined(self):
        rows = [["Name", "Section"], ["Ada", "Open"], ["Ben", "U1800"]]
        for registration in (False, True):
            with self.subTest(registration=registration), self.assertRaisesRegex(ValueError, "Choose one section"):
                parse_feed_rows(rows, registration=registration)
        schedules = [["Name", "Section"], ["Ada", "Open 3-Day"], ["Ben", "Open 4-Day"]]
        with self.assertRaisesRegex(ValueError, "Choose one section"):
            parse_feed_rows(schedules)
        selected = parse_feed_rows(schedules, section="Open 4-Day", registration=True)
        self.assertEqual([p["name"] for p in selected["players"]], ["Ben"])
        family = parse_feed_rows(schedules, section="Open", registration=True)
        self.assertEqual(len(family["players"]), 2)

    def test_provider_id_column_is_not_guessed_for_other_sources(self):
        rows = [["Player", "ID#", "Rtng", "Bye rounds"], ["Ada", "12345678", "1800", "1,3"]]
        provider = parse_feed_rows(rows, registration=True, provider="chessroster")
        player = provider["players"][0]
        self.assertEqual((player["id"], player["usChessId"], player["rating"]), ("1", "12345678", 1800))
        generic = parse_feed_rows(rows)
        self.assertNotIn("usChessId", generic["players"][0])
        self.assertEqual(generic["players"][0]["id"], "12345678")

    def test_requested_bye_notation_is_strict_and_never_becomes_history(self):
        for text in ("0", "100", "1,1", "2-4", "0.25pt: 3", "3, 0pt:", "won round 1", "0pt: , 1pt: 3"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_feed_rows([["Name", "Requested byes"], ["Ada", text]])
        source = parse_feed_rows([["Name", "Scheduled byes"], ["Ada", "0pt: 1; 0.5pt: 2,3; 1pt: 4"]])
        self.assertEqual([b["points"] for b in source["players"][0]["scheduledByes"]], [0, .5, .5, 1])
        self.assertEqual(source["players"][0]["results"], [])

    def test_ambiguous_byes_column_warns_outside_registration(self):
        source = parse_feed_rows([["Name", "Byes"], ["Ada", "1"]])
        self.assertEqual(source["players"][0].get("scheduledByes", []), [])
        self.assertTrue(any("ambiguous Byes" in warning for warning in source["warnings"]))

    def test_provider_zero_bye_suffix_is_explicit_and_scoped(self):
        rows = [["Name", "Bye rounds"], ["Ada", "5z,6,7"]]
        with self.assertRaisesRegex(ValueError, "Unrecognized requested-bye"):
            parse_feed_rows(rows)
        source = parse_feed_rows(rows, registration=True, provider="chessroster")
        self.assertEqual(source["players"][0]["scheduledByes"], [{"round": 5, "points": 0}, {"round": 6, "points": .5}, {"round": 7, "points": .5}])

    def test_html_table_retains_registration_context(self):
        data = b'<h1>Entry List</h1><table><tr><th>Name</th><th>Section</th><th>Rtng</th><th>Byes</th></tr><tr><td>Ada</td><td>Open 3-Day</td><td>1800</td><td>1</td></tr><tr><td>Ben</td><td>Open 4-Day</td><td>1700</td><td></td></tr></table>'
        source = parse_feed_bytes(data, "entrylist.html", registration=True, provider="kingregistration")
        self.assertEqual(len(source["players"]), 2)
        self.assertEqual(source["players"][0]["scheduledByes"], [{"round": 1, "points": .5}])

    def test_registration_excludes_scores_and_history_even_when_present(self):
        source = parse_feed_rows([["Name", "Points", "R1"], ["Ada", "7", "W2w"], ["Ben", "6", "L1b"]], registration=True)
        self.assertTrue(all(not p["results"] and "reportedScore" not in p for p in source["players"]))
        self.assertEqual(source["completedRounds"], 0)
        self.assertEqual(source["feed"]["excludedHistoryColumns"], [1])
        self.assertTrue(source["feed"]["excludedScoreColumn"])
        self.assertTrue(any("discarded" in warning for warning in source["warnings"]))

    def test_bye_preview_learns_requests_and_preserves_reviewed_conflicts(self):
        current = new_follow({"name": "Weekend", "rounds": 5})
        source = parse_feed_rows([["Name", "USCF ID", "Requested byes"], ["Ada", "12345678", "1,3"]])
        first = preview_feed(current, source)
        self.assertEqual(first["summary"]["requestedByes"]["added"], 2)
        reviewed = first["tournament"]
        reviewed["players"][0]["scheduledByes"][0]["points"] = 0
        second = preview_feed(reviewed, parse_feed_rows([["Name", "USCF ID", "Requested byes"], ["Ada", "12345678", "1,4"]]))
        self.assertEqual(second["tournament"]["players"][0]["scheduledByes"], [{"round": 1, "points": 0}, {"round": 3, "points": .5}, {"round": 4, "points": .5}])
        self.assertEqual(second["summary"]["requestedByes"], {"added": 1, "conflicts": 1})
        self.assertTrue(any(x["field"] == "scheduledByes" for x in second["summary"]["setupDifferences"]))

    def test_announced_event_setup_is_learned_only_when_unknown(self):
        current = new_follow({"name": "Weekend"})
        source = parse_feed_rows([["Name", "Rating"], ["Ada", "1800"]], registration=True)
        source["feed"].update(provider="kingregistration", announcedSetup={"rounds": 7, "profile": "us-chess", "schedulePolicy": "merge", "mergeRound": 2})
        before = deepcopy(current)
        first = preview_feed(current, source)
        t = first["tournament"]
        self.assertEqual(current, before)
        self.assertEqual(t["rounds"], 7)
        self.assertEqual(t["tracking"]["profile"], "us-chess")
        self.assertEqual(t["sourceSettings"], {"schedulePolicy": "merge", "mergeRound": 2})
        self.assertEqual(len(first["summary"]["learnedSetup"]), 5)
        self.assertEqual(t["tracking"]["acceleration"], "unknown")
        self.assertIsNone(t["tracking"]["firstRoundColor"])
        source["feed"]["announcedSetup"].update(rounds=9, profile="fide-dutch", mergeRound=3)
        second = preview_feed(t, source)
        self.assertEqual(second["tournament"]["rounds"], 7)
        self.assertEqual(second["tournament"]["tracking"]["profile"], "us-chess")
        self.assertEqual(second["tournament"]["sourceSettings"]["mergeRound"], 2)
        self.assertEqual(len(second["summary"]["setupDifferences"]), 3)

    def test_arbitrary_source_cannot_claim_provider_announcements(self):
        source = parse_feed_rows([["Name"], ["Ada"]])
        source["feed"]["announcedSetup"] = {"rounds": 7, "profile": "us-chess"}
        proposal = preview_feed(new_follow({"name": "Weekend"}), source)
        self.assertFalse(proposal["tournament"]["tracking"]["roundsKnown"])
        self.assertEqual(proposal["summary"]["learnedSetup"], [])


    def test_source_hypotheses_remain_assumed_and_round_scoped(self):
        source = parse_feed_rows([["Name", "Rating"], ["Ada", "1800"]], registration=True, provider="chessroster")
        source["feed"].update(assumedSetup={"profile": "us-chess", "schedulePolicy": "separate"}, poolPolicyScope="round-one-only")
        source["sourceSettings"] = {"schedulePolicy": "separate", "schedulePolicyUntilRound": 1}
        result = preview_feed(new_follow({"name": "Weekend"}), source)
        tracking = result["tournament"]["tracking"]
        self.assertEqual(tracking["profile"], "unknown")
        self.assertEqual(tracking["assumedProfile"], "us-chess")
        self.assertEqual(result["tournament"]["sourceSettings"]["schedulePolicyUntilRound"], 1)
        hypotheses = [item for item in result["summary"]["learnedSetup"] if item["field"] in {"profile", "schedulePolicy"}]
        self.assertTrue(all(item["certainty"] == "assumed" for item in hypotheses))
        self.assertEqual(result["summary"]["sourceDetails"]["poolPolicyScope"], "round-one-only")
        known = new_follow({"name": "Weekend", "profile": "fide-dutch", "schedulePolicy": "single"})
        preserved = preview_feed(known, source)
        self.assertEqual(preserved["tournament"]["tracking"]["profile"], "fide-dutch")
        self.assertEqual(preserved["tournament"]["sourceSettings"]["schedulePolicy"], "single")
        self.assertNotIn("schedulePolicyUntilRound", preserved["tournament"]["sourceSettings"])
        self.assertEqual(len(preserved["summary"]["setupDifferences"]), 2)

    def test_default_event_identity_learned_without_overwriting_custom_identity(self):
        source = parse_feed_rows([["Name"], ["Ada"]], registration=True, provider="kingregistration")
        source.update(name="Example Festival", section="Championship")
        learned = preview_feed(new_follow({"name": "Your tournament"}), source)["tournament"]
        self.assertEqual((learned["name"], learned["section"]), ("Example Festival", "Championship"))
        preserved = preview_feed(new_follow({"name": "My event", "section": "My section"}), source)["tournament"]
        self.assertEqual((preserved["name"], preserved["section"]), ("My event", "My section"))

    def test_announced_procedure_upgrades_hypothesis_without_touching_selected_rules(self):
        source = parse_feed_rows([["Name"], ["Ada"]], registration=True, provider="kingregistration")
        source["feed"]["announcedSetup"] = {"profile": "us-chess"}
        current = new_follow({"name": "Weekend"})
        current["tracking"]["assumedProfile"] = "fide-dutch"
        current["rules"] = {"profile": "fide-dutch"}
        result = preview_feed(current, source)
        self.assertEqual(result["tournament"]["tracking"]["profile"], "us-chess")
        self.assertEqual(result["tournament"]["rules"], {"profile": "fide-dutch"})
        self.assertTrue(any(item["field"] == "assumedProfile" for item in result["summary"]["setupDifferences"]))


if __name__ == "__main__":
    unittest.main()
