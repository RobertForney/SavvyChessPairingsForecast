"""Independent sections can be appended without sharing round histories."""
from copy import deepcopy
import json
import unittest

from app import director
from app.director_run import (add_section, create_run, operate_section,
                              registration_event, run_status, validate_run)


def event(section="Open", rounds=2):
    tournament, rules = director.create_event({"name": "Section fixture", "section": section,
        "rounds": rounds, "profile": "us-chess", "firstRoundColor": "W", "acknowledgeEngineLimits": True})
    for name, rating in (("Ada", 2100), ("Ben", 2000), ("Cara", 1900), ("Dave", 1800)):
        tournament = director.upsert_player(tournament, {"name": name, "rating": rating})
    return tournament, rules


def two_sections(rounds=2):
    run = create_run("Club Weekender")
    for key, label in (("open", "Open"), ("u1300", "U1300")):
        tournament, rules = event(label, rounds)
        run = add_section(run, key, tournament, rules)
    return run


def issue(run, key):
    run = operate_section(run, key, "draft")
    draft_id = run["sections"][key]["tournament"]["managed"]["draft"]["id"]
    return operate_section(run, key, "issue", draft_id=draft_id)


def finish(run, key):
    active = run["sections"][key]["tournament"]["managed"]["rounds"][-1]
    run = operate_section(run, key, "results", results=[{"board": b["board"], "result": "D"}
        for b in active["snapshot"]["pairings"]])
    return operate_section(run, key, "close")


class DirectorRunTests(unittest.TestCase):
    def test_add_after_entire_run_completes_preserves_closed_section(self):
        run = create_run("Append after completion")
        self.assertEqual(run_status(run)["stage"], "empty")
        tournament, rules = event(rounds=1)
        run = add_section(run, "open", tournament, rules)
        run = finish(issue(run, "open"), "open")
        self.assertEqual(run_status(run)["stage"], "complete")
        before = deepcopy(run)
        other, other_rules = event("U1300")
        appended = add_section(run, "u1300", other, other_rules)
        self.assertEqual(run, before)
        self.assertEqual(appended["sections"]["open"], before["sections"]["open"])
        self.assertEqual(run_status(appended)["stage"], "active")
        self.assertEqual(run_status(appended)["sections"]["open"]["stage"], "complete")
        self.assertEqual(appended["sections"]["u1300"]["tournament"]["completedRounds"], 0)

    def test_add_during_play_preserves_snapshot_results_and_identity(self):
        run = create_run("Append during play")
        tournament, rules = event()
        run = add_section(run, "open", tournament, rules)
        run = operate_section(issue(run, "open"), "open", "results", results=[{"board": 1, "result": "W"}])
        original = deepcopy(run["sections"]["open"])
        other, other_rules = event("U1300")
        appended = add_section(run, "u1300", other, other_rules)
        self.assertEqual(appended["sections"]["open"], original)
        self.assertEqual(run_status(appended)["sections"]["open"]["stage"], "in-progress")
        self.assertFalse(run_status(appended)["sections"]["open"]["canClose"])
        self.assertEqual(appended["revision"], run["revision"] + 1)

    def test_shared_player_ids_stay_scoped_and_rounds_advance_independently(self):
        run = two_sections()
        ids = [{p["id"] for p in value["tournament"]["players"]} for value in run["sections"].values()]
        self.assertEqual(ids[0], ids[1])
        run = operate_section(run, "u1300", "draft")
        untouched = deepcopy(run["sections"]["u1300"])
        run = finish(issue(run, "open"), "open")
        self.assertEqual(run["sections"]["u1300"], untouched)
        self.assertEqual(run["sections"]["open"]["tournament"]["completedRounds"], 1)
        self.assertTrue(all(not p["results"] for p in run["sections"]["u1300"]["tournament"]["players"]))
        open_before = deepcopy(run["sections"]["open"])
        draft_id = run["sections"]["u1300"]["tournament"]["managed"]["draft"]["id"]
        run = finish(operate_section(run, "u1300", "issue", draft_id=draft_id), "u1300")
        self.assertEqual(run["sections"]["open"], open_before)

    def test_json_restart_preserves_draft_and_issued_snapshot(self):
        run = operate_section(issue(two_sections(), "open"), "u1300", "draft")
        restarted = validate_run(json.loads(json.dumps(run)))
        self.assertEqual(restarted, run)
        self.assertTrue(run_status(restarted)["sections"]["u1300"]["canIssue"])
        draft = restarted["sections"]["u1300"]["tournament"]["managed"]["draft"]
        before_open = deepcopy(restarted["sections"]["open"])
        updated = operate_section(restarted, "u1300", "issue", draft_id=draft["id"])
        self.assertEqual(updated["sections"]["open"], before_open)

    def test_failed_operations_and_stale_revision_do_not_mutate_run(self):
        run = operate_section(two_sections(), "open", "draft")
        before = deepcopy(run)
        operations = [lambda: operate_section(run, "open", "issue", draft_id="wrong-draft"),
            lambda: operate_section(run, "open", "close"),
            lambda: operate_section(run, "u1300", "results", results=[{"board": 1, "result": "W"}]),
            lambda: operate_section(run, "u1300", "draft", expected_revision=run["revision"] - 1),
            lambda: operate_section(run, "missing", "draft"),
            lambda: operate_section(run, "open", "unsupported")]
        for operation in operations:
            with self.assertRaises(ValueError):
                operation()
            self.assertEqual(run, before)

    def test_duplicate_keys_event_identities_and_unsafe_keys_are_rejected(self):
        run = two_sections()
        before = deepcopy(run)
        tournament, rules = event("Another")
        original = run["sections"]["open"]
        for key, item, config in [("open", tournament, rules),
                ("copy", original["tournament"], original["rules"]),
                ("../escape", tournament, rules), ("", tournament, rules)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                add_section(run, key, item, config)
            self.assertEqual(run, before)

    def test_malformed_backup_and_tampered_round_rejected(self):
        run = issue(two_sections(), "open")
        broken = []
        wrong = deepcopy(run)
        wrong["schemaVersion"] = 999
        broken.append(wrong)
        wrong = deepcopy(run)
        wrong["sections"]["open"].pop("rules")
        broken.append(wrong)
        wrong = deepcopy(run)
        wrong["audit"] = []
        broken.append(wrong)
        wrong = deepcopy(run)
        wrong["sections"]["open"]["tournament"]["managed"]["rounds"][0]["snapshot"]["pairings"][0]["white"]["name"] = "Altered"
        broken.append(wrong)
        wrong = deepcopy(run)
        wrong["sections"]["u1300"] = deepcopy(wrong["sections"]["open"])
        broken.append(wrong)
        for item in broken:
            with self.assertRaises(ValueError):
                validate_run(item)

    def test_incomplete_closure_cannot_advance_any_section(self):
        run = operate_section(issue(two_sections(), "open"), "open", "results", results=[{"board": 1, "result": "W"}])
        before = deepcopy(run)
        with self.assertRaises(ValueError):
            operate_section(run, "open", "close")
        self.assertEqual(run, before)
        self.assertEqual([item["tournament"]["completedRounds"] for item in run["sections"].values()], [0, 0])

    def test_reopen_and_discard_are_local_to_selected_section(self):
        run = finish(issue(two_sections(), "open"), "open")
        run = operate_section(run, "u1300", "draft")
        untouched = deepcopy(run["sections"]["u1300"])
        reopened = operate_section(run, "open", "reopen", reason="Correct a practice outcome")
        self.assertEqual(reopened["sections"]["u1300"], untouched)
        self.assertEqual(reopened["sections"]["open"]["tournament"]["completedRounds"], 0)
        before_open = deepcopy(reopened["sections"]["open"])
        discarded = operate_section(reopened, "u1300", "discard")
        self.assertEqual(discarded["sections"]["open"], before_open)
        self.assertIsNone(discarded["sections"]["u1300"]["tournament"]["managed"]["draft"])


class RegistrationEventTests(unittest.TestCase):
    def roster(self):
        return {"name": "Source", "section": "U1300", "rounds": 50, "completedRounds": 0,
            "warnings": ["Setup incomplete"], "provenance": {"source": "https://example.org/registration"},
            "feed": {"reportType": "registration"}, "players": [
                {"id": "source-a", "name": "Ada", "rating": 1250, "pairingRating": 1200,
                 "usChessId": "12345678", "fideId": "1234567", "results": [], "scheduledByes": [{"round": 1, "points": .5}]},
                {"id": "source-b", "name": "Ben", "rating": 0, "results": []}]}

    def setup(self):
        return {"rounds": 7, "profile": "us-chess", "firstRoundColor": "W",
            "acknowledgeEngineLimits": True, "warnings": ["Seven rounds assumed for practice."]}

    def test_registration_preserves_ratings_ids_byes_and_mapping_without_history(self):
        roster = self.roster()
        before = deepcopy(roster)
        tournament, rules = registration_event(roster, self.setup())
        self.assertEqual(roster, before)
        ada, ben = tournament["players"]
        self.assertEqual((ada["rating"], ada["pairingRating"], ben["rating"]), (1250, 1200, 0))
        self.assertEqual((ada["usChessId"], ada["fideId"]), ("12345678", "1234567"))
        self.assertEqual(ada["scheduledByes"], [{"round": 1, "points": .5}])
        self.assertTrue(all(not p["results"] for p in tournament["players"]))
        self.assertEqual(tournament["completedRounds"], 0)
        self.assertEqual(rules["profile"], "us-chess")
        self.assertIn("Seven rounds assumed for practice.", tournament["warnings"])
        source = tournament["registrationSource"]
        self.assertFalse(source["settingsConfirmed"])
        self.assertEqual([(item["sourceId"], item["localId"]) for item in source["identityMap"]],
                         [("source-a", ada["id"]), ("source-b", ben["id"])])

    def test_history_points_and_completed_rounds_cannot_enter_registration_path(self):
        for field in ("initialScore", "reportedScore", "sourceReportedScore", "score"):
            roster = self.roster()
            roster["players"][0][field] = .5
            with self.subTest(field=field), self.assertRaises(ValueError):
                registration_event(roster, self.setup())
        roster = self.roster()
        roster["players"][0]["results"] = [{"round": 1, "result": "HBYE"}]
        with self.assertRaises(ValueError):
            registration_event(roster, self.setup())
        roster = self.roster()
        roster["completedRounds"] = 1
        with self.assertRaises(ValueError):
            registration_event(roster, self.setup())

    def test_round_count_profile_and_color_must_be_explicit(self):
        for field in ("rounds", "profile", "firstRoundColor"):
            setup = self.setup()
            setup.pop(field)
            with self.subTest(field=field), self.assertRaises(ValueError):
                registration_event(self.roster(), setup)

    def test_combined_schedule_pools_are_not_silently_flattened(self):
        roster = self.roster()
        roster["players"][0]["schedule"] = "Open 3-Day"
        roster["players"][1]["schedule"] = "Open 4-Day"
        roster["sourceSettings"] = {"schedulePolicy": "separate", "schedulePolicyUntilRound": 1}
        with self.assertRaises(ValueError):
            registration_event(roster, self.setup())


if __name__ == "__main__":
    unittest.main()
