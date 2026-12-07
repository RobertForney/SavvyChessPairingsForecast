from copy import deepcopy
import unittest

from app.feeds import snapshot_hash
from app.pairing_edits import apply_pairing_edit, preview_pairing_edit


def event():
    players = [{"id": i, "name": i.upper(), "rating": 1600, "results": []} for i in "abcd"]
    for a, b in [("a", "b"), ("c", "d")]:
        for identifier, opponent, color, result in [(a, b, "W", "W"), (b, a, "B", "L")]:
            player = next(p for p in players if p["id"] == identifier)
            player["results"] = [{"round": 1, "opponentId": opponent, "color": color, "result": result, "played": True},
                                 {"round": 2, "opponentId": None, "color": None, "result": "HBYE", "played": False}]
    return {"name": "External event", "rounds": 5, "completedRounds": 1, "players": players,
            "tracking": {"enabled": True}, "sourceSettings": {"schedulePolicy": "single"},
            "prohibitedPairs": [["a", "d"]], "provenance": {"source": "https://example.org/standings"}}


def edit(boards=None, byes=None, **kw):
    return {"round": 1, "reason": "TD corrected the published boards", "boards": boards if boards is not None else [
        {"whiteId": "a", "blackId": "d", "result": "UNPLAYED"},
        {"whiteId": "c", "blackId": "b", "result": "UNPLAYED"}], "byes": byes or [], **kw}


class PairingEditTests(unittest.TestCase):
    def test_swap_clears_results_reciprocally_without_mutating_source(self):
        source = event(); before = deepcopy(source)
        preview = preview_pairing_edit(source, edit())
        self.assertEqual(source, before)
        self.assertEqual(preview["summary"]["changedPlayers"], 4)
        self.assertEqual(len(preview["summary"]["discardedOrChangedOutcomes"]), 4)
        players = {p["id"]: p for p in preview["tournament"]["players"]}
        self.assertEqual(players["a"]["results"][0], {"round": 1, "opponentId": "d", "color": "W", "result": "UNPLAYED", "played": False})
        self.assertEqual(players["d"]["results"][0]["opponentId"], "a")
        self.assertEqual(players["d"]["results"][0]["color"], "B")
        self.assertTrue(preview["summary"]["requiresOutcomeReview"])
        self.assertEqual(preview["tournament"]["completedRounds"], 1)

    def test_previous_outcome_requires_review_before_apply(self):
        source = event(); preview = preview_pairing_edit(source, edit())
        with self.assertRaisesRegex(ValueError, "acknowledge"):
            apply_pairing_edit(source, preview)
        result = apply_pairing_edit(source, preview, True)
        self.assertEqual(result["provenance"]["pairingCorrections"][0]["reason"], edit()["reason"])
        self.assertNotIn("pairingCorrections", source["provenance"])

    def test_new_encounter_does_not_accept_carried_win(self):
        body = edit(); body["boards"][0]["result"] = "W"
        with self.assertRaisesRegex(ValueError, "cannot inherit"):
            preview_pairing_edit(event(), body)

    def test_explicit_verified_new_outcome_allowed(self):
        body = edit(); body["boards"][0].update(result="W", confirmedResult=True)
        result = preview_pairing_edit(event(), body)["tournament"]
        players = {p["id"]: p for p in result["players"]}
        self.assertEqual(players["a"]["results"][0]["result"], "W")
        self.assertEqual(players["d"]["results"][0]["result"], "L")

    def test_color_only_correction_preserves_player_outcomes(self):
        body = edit([{"whiteId": "b", "blackId": "a", "result": "L"}, {"whiteId": "c", "blackId": "d", "result": "W"}])
        preview = preview_pairing_edit(event(), body)
        players = {p["id"]: p for p in preview["tournament"]["players"]}
        self.assertEqual(players["a"]["results"][0]["result"], "W")
        self.assertEqual(players["a"]["results"][0]["color"], "B")
        self.assertFalse(preview["summary"]["requiresOutcomeReview"])

    def test_unchanged_records_retain_source_metadata(self):
        source = event(); source["players"][0]["results"][0]["sourceRow"] = 23
        body = edit([{"whiteId": "a", "blackId": "b", "result": "W"}, {"whiteId": "c", "blackId": "d", "result": "W"}])
        preview = preview_pairing_edit(source, body)
        self.assertEqual(preview["summary"]["changedPlayers"], 0)
        self.assertEqual(preview["tournament"]["players"][0]["results"][0]["sourceRow"], 23)

    def test_other_rounds_and_forecast_restrictions_unchanged(self):
        source = event(); result = preview_pairing_edit(source, edit())["tournament"]
        self.assertEqual(result["prohibitedPairs"], source["prohibitedPairs"])
        self.assertEqual(result["sourceSettings"], source["sourceSettings"])
        for old, new in zip(source["players"], result["players"]):
            self.assertEqual(old["results"][1], new["results"][1])

    def test_removing_board_is_explicit_in_preview(self):
        preview = preview_pairing_edit(event(), edit([{ "whiteId": "a", "blackId": "b", "result": "W"}]))
        removed = [c for c in preview["summary"]["changes"] if c["proposed"] is None]
        self.assertEqual({c["playerId"] for c in removed}, {"c", "d"})
        self.assertTrue(preview["summary"]["requiresOutcomeReview"])

    def test_byes_and_custom_pairing_bye_points(self):
        preview = preview_pairing_edit(event(), edit([], [{"playerId": "a", "result": "BYE", "points": .5},
                                                         {"playerId": "b", "result": "HBYE"},
                                                         {"playerId": "c", "result": "ZERO"},
                                                         {"playerId": "d", "result": "UNPLAYED"}]))
        players = {p["id"]: p for p in preview["tournament"]["players"]}
        self.assertEqual(players["a"]["results"][0]["points"], .5)
        self.assertEqual(players["b"]["results"][0]["result"], "HBYE")
        self.assertTrue(all(p["results"][0]["color"] is None and not p["results"][0]["played"] for p in players.values()))

    def test_forfeit_pair_is_reciprocal_without_played_colors(self):
        body = edit(); body["boards"][0].update(result="FORFEIT_WIN", confirmedResult=True)
        result = preview_pairing_edit(event(), body)["tournament"]
        records = {p["id"]: p["results"][0] for p in result["players"]}
        self.assertEqual(records["d"]["result"], "FORFEIT_LOSS")
        self.assertIsNone(records["a"]["color"])
        self.assertFalse(records["a"]["played"])

    def test_double_forfeit_retained_as_two_losses(self):
        body = edit(); body["boards"][0].update(result="DOUBLE_FORFEIT", confirmedResult=True)
        result = preview_pairing_edit(event(), body)["tournament"]
        records = {p["id"]: p["results"][0] for p in result["players"]}
        self.assertEqual(records["a"]["result"], "FORFEIT_LOSS")
        self.assertEqual(records["d"]["result"], "FORFEIT_LOSS")

    def test_new_round_with_pending_assignments_does_not_invent_completion(self):
        body = edit(round=3)
        result = preview_pairing_edit(event(), body)["tournament"]
        self.assertEqual(result["completedRounds"], 1)
        self.assertEqual(result["players"][0]["results"][-1]["result"], "UNPLAYED")

    def test_round_complete_requires_all_final_outcomes(self):
        body = edit(round=2, advanceCompletedRound=True)
        with self.assertRaisesRegex(ValueError, "final outcome"):
            preview_pairing_edit(event(), body)
        for board in body["boards"]:
            board.update(result="D", confirmedResult=True)
        result = preview_pairing_edit(event(), body)["tournament"]
        self.assertEqual(result["completedRounds"], 2)

    def test_cannot_skip_round_completion_boundary(self):
        with self.assertRaisesRegex(ValueError, "next recorded"):
            preview_pairing_edit(event(), edit(round=3, advanceCompletedRound=True))

    def test_stale_preview_rejected(self):
        source = event(); preview = preview_pairing_edit(source, edit())
        source["name"] = "Changed"
        with self.assertRaisesRegex(ValueError, "workspace changed"):
            apply_pairing_edit(source, preview, True)

    def test_managed_events_blocked_at_preview_and_apply(self):
        source = event(); preview = preview_pairing_edit(source, edit())
        source["managed"] = {"enabled": True}
        with self.assertRaisesRegex(ValueError, "Run tournament"):
            preview_pairing_edit(source, edit())
        with self.assertRaisesRegex(ValueError, "Run tournament"):
            apply_pairing_edit(source, preview, True)

    def test_duplicate_player_or_self_pair_rejected(self):
        for boards in [[{"whiteId": "a", "blackId": "a"}], [{"whiteId": "a", "blackId": "b"}, {"whiteId": "c", "blackId": "b"}]]:
            with self.assertRaisesRegex(ValueError, "more than once"):
                preview_pairing_edit(event(), edit(boards))

    def test_unknown_player_and_bad_outcome_rejected(self):
        for board in [{"whiteId": "a", "blackId": "no"}, {"whiteId": "a", "blackId": "b", "result": "1-0"}]:
            with self.assertRaises(ValueError):
                preview_pairing_edit(event(), edit([board]))

    def test_required_reason_and_boolean_flags(self):
        for overrides in [{"reason": ""}, {"round": True}, {"advanceCompletedRound": "yes"}]:
            with self.assertRaises(ValueError):
                preview_pairing_edit(event(), edit(**overrides))


    def test_manual_board_cancels_only_contradictory_selected_round_request(self):
        source = event()
        source["players"][0]["scheduledByes"] = [{"round": 1, "points": .5}, {"round": 3, "points": .5}]
        preview = preview_pairing_edit(source, edit())
        self.assertEqual(preview["tournament"]["players"][0]["scheduledByes"], [{"round": 3, "points": .5}])
        self.assertEqual(len(preview["summary"]["cancelledRequests"]), 1)
        self.assertEqual(preview["summary"]["cancelledRequests"][0]["previousRequest"], {"round": 1, "points": .5})
        self.assertEqual(preview["tournament"]["players"][0]["results"][0]["result"], "UNPLAYED")
        applied = apply_pairing_edit(source, preview, True)
        self.assertEqual(len(applied["provenance"]["pairingCorrections"][0]["cancelledRequests"]), 1)
        self.assertEqual(len(source["players"][0]["scheduledByes"]), 2)

    def test_unchanged_actual_game_can_review_and_cancel_conflicting_request(self):
        source = event()
        for p in source["players"]:
            p["results"] = [r for r in p["results"] if r["round"] == 1]
        source["players"][0]["scheduledByes"] = [{"round": 1, "points": .5}]
        body = edit([{"whiteId": "a", "blackId": "b", "result": "W"}, {"whiteId": "c", "blackId": "d", "result": "W"}])
        preview = preview_pairing_edit(source, body)
        self.assertEqual(preview["summary"]["changedPlayers"], 0)
        self.assertTrue(preview["summary"]["requiresOutcomeReview"])
        with self.assertRaisesRegex(ValueError, "bye requests"):
            apply_pairing_edit(source, preview)
        applied = apply_pairing_edit(source, preview, True)
        from app.pairing import audit_history, normalize_rules
        issues, _ = audit_history(applied, normalize_rules())
        self.assertFalse(any("scheduled bye" in issue for issue in issues), issues)

    def test_matching_bye_request_preserved(self):
        source = event(); source["players"][0]["scheduledByes"] = [{"round": 1, "points": .5}, {"round": 4, "points": 1}]
        preview = preview_pairing_edit(source, edit([], [{"playerId": "a", "result": "HBYE"}]))
        self.assertEqual(preview["summary"]["cancelledRequests"], [])
        self.assertEqual(preview["tournament"]["players"][0]["scheduledByes"], source["players"][0]["scheduledByes"])

    def test_unassigned_unknown_does_not_cancel_announced_request(self):
        source = event(); source["players"][0]["scheduledByes"] = [{"round": 1, "points": .5}]
        preview = preview_pairing_edit(source, edit([], [{"playerId": "a", "result": "UNPLAYED"}]))
        self.assertEqual(preview["summary"]["cancelledRequests"], [])
        self.assertEqual(preview["tournament"]["players"][0]["scheduledByes"], source["players"][0]["scheduledByes"])


    def test_pending_correction_blocks_only_for_missing_outcomes_after_request_cancel(self):
        source = event()
        for p in source["players"]:
            p["results"] = [r for r in p["results"] if r["round"] == 1]
        source["players"][0]["scheduledByes"] = [{"round": 1, "points": .5}]
        preview = preview_pairing_edit(source, edit())
        applied = apply_pairing_edit(source, preview, True)
        from app.pairing import audit_history, normalize_rules
        issues, _ = audit_history(applied, normalize_rules())
        self.assertEqual(len(issues), 4, issues)
        self.assertTrue(all("has no final result" in issue for issue in issues), issues)


if __name__ == "__main__":
    unittest.main()
