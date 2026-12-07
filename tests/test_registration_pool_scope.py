import unittest

from app.follow import new_follow, update_follow, workspace_forecast
from app.pairing import normalize_rules
from app.validation import validate_tournament


class RegistrationPoolScopeTests(unittest.TestCase):
    def event(self):
        event = new_follow({"name": "Two schedules", "rounds": 5, "profile": "us-chess", "schedulePolicy": "separate"})
        event["players"] = [
            {"id": "a", "name": "A", "rating": 1900, "schedule": "Open 3-Day", "results": [{"round": 1, "opponentId": "b", "result": "W", "color": "W"}]},
            {"id": "b", "name": "B", "rating": 1800, "schedule": "Open 3-Day", "results": [{"round": 1, "opponentId": "a", "result": "L", "color": "B"}]},
            {"id": "c", "name": "C", "rating": 1700, "schedule": "Open 4-Day", "results": [{"round": 1, "opponentId": "d", "result": "W", "color": "W"}]},
            {"id": "d", "name": "D", "rating": 1600, "schedule": "Open 4-Day", "results": [{"round": 1, "opponentId": "c", "result": "L", "color": "B"}]},
        ]
        event["completedRounds"] = 1
        event["sourceSettings"].update(schedulePolicyUntilRound=1, registrationPoolAssumption=True)
        return validate_tournament(event)

    def test_next_round_blocks_until_pool_policy_is_confirmed(self):
        result = workspace_forecast(self.event(), normalize_rules({"profile": "us-chess"}))
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(any("Confirm whether schedules" in issue for issue in result["issues"]))

    def test_saving_other_details_does_not_confirm_assumption(self):
        event = update_follow(self.event(), {"name": "Renamed", "schedulePolicy": "separate"})
        self.assertEqual(event["sourceSettings"]["schedulePolicyUntilRound"], 1)

    def test_explicit_confirmation_removes_scope(self):
        event = update_follow(self.event(), {"schedulePolicy": "separate", "confirmSchedulePolicy": True})
        self.assertNotIn("schedulePolicyUntilRound", event["sourceSettings"])

    def test_announced_merge_unlocks_next_round(self):
        event = update_follow(self.event(), {"schedulePolicy": "merge", "mergeRound": 2})
        self.assertNotIn("schedulePolicyUntilRound", event["sourceSettings"])
        result = workspace_forecast(event, normalize_rules({"profile": "us-chess"}))
        self.assertEqual(result["status"], "ok", result.get("issues"))
        self.assertEqual(len(result["pairings"]), 2)

    def test_confirmation_is_a_boolean(self):
        with self.assertRaisesRegex(ValueError, "true or false"):
            update_follow(self.event(), {"schedulePolicy": "separate", "confirmSchedulePolicy": "yes"})
