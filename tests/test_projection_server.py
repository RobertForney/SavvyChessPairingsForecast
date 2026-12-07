"""Live HTTP flow: import assignments, project R3, enter one result, reassess."""
from copy import deepcopy
import unittest

import test_confidence_server as confidence_server
from test_projection import live_event, fixed_settings, RULES
from app.follow import new_follow


class ProjectionServerTests(unittest.TestCase):
    setUpClass = classmethod(confidence_server.ConfidenceServerTests.setUpClass.__func__)
    tearDownClass = classmethod(confidence_server.ConfidenceServerTests.tearDownClass.__func__)
    request = confidence_server.ConfidenceServerTests.request

    def setUp(self):
        actual = live_event()
        event = new_follow({"name":"Live section", "rounds":4, "profile":"us-chess", "firstRoundColor":"W", "acceleration":"none", "schedulePolicy":"single"})
        event.update(players=actual["players"], completedRounds=1, latestRound=2, forecastSettings=fixed_settings())
        event["tracking"]["startingOrderKnown"] = True
        self.store.apply(event, RULES, replace_workspace=True)

    def test_default_api_projects_round_three_without_changing_saved_history(self):
        before = deepcopy(self.store.tournament), self.store.path.read_bytes()
        result = self.request("/api/confidence", {})["confidence"]
        self.assertEqual(result["targetRound"], 3)
        self.assertEqual(result["projection"]["actualCompletedRounds"], 1)
        self.assertEqual(result["factors"]["missingResults"]["outcomeCombinations"], 9)
        self.assertEqual((self.store.tournament,self.store.path.read_bytes()), before)

    def test_reviewed_one_board_result_reduces_scenarios_and_preserves_other_board(self):
        first_round = [[deepcopy(r) for r in p["results"] if r["round"]==1] for p in self.store.tournament["players"]]
        preview = self.request("/api/pairings/edit/preview", {"round":2,"reason":"Players confirmed a draw",
            "boards":[{"whiteId":"a","blackId":"c","result":"D","played":True},
                      {"whiteId":"b","blackId":"d","result":"UNPLAYED","played":False}], "byes":[]})
        self.assertEqual(self.store.tournament["completedRounds"], 1)
        self.request("/api/pairings/edit/apply", {"previewId":preview["previewId"]})
        result = self.request("/api/confidence", {})["confidence"]
        self.assertEqual(result["targetRound"], 3)
        self.assertEqual(result["factors"]["missingResults"]["outcomeCombinations"], 3)
        self.assertEqual(self.store.tournament["completedRounds"], 1)
        for index, player in enumerate(self.store.tournament["players"]):
            self.assertEqual([r for r in player["results"] if r["round"]==1], first_round[index])
            if player["id"] in {"b","d"}:
                self.assertEqual(player["results"][1]["result"], "UNPLAYED")

    def test_missing_assignment_and_invalid_targets_do_not_modify_state(self):
        before = self.store.path.read_bytes()
        for target in (True,1,4):
            self.request("/api/confidence", {"targetRound":target}, 400)
            self.assertEqual(self.store.path.read_bytes(), before)
        broken = deepcopy(self.store.tournament)
        broken["players"][-1]["results"] = broken["players"][-1]["results"][:1]
        self.store.apply(broken)
        before = self.store.path.read_bytes()
        self.request("/api/confidence", {"targetRound":3}, 400)
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_follow_table_result_patch_preserves_untouched_games_and_refreshes_analysis(self):
        before = deepcopy(self.store.tournament), self.store.path.read_bytes()
        state = self.store.state()
        preview = self.request("/api/pairings/results/preview", {
            "expectedHash": state["workspaceHash"], "round": 2,
            "results": [{"whiteId": "a", "blackId": "c", "result": "D"}]})
        self.assertEqual((self.store.tournament, self.store.path.read_bytes()), before)
        saved = self.request("/api/pairings/edit/apply", {"previewId": preview["previewId"]})
        self.assertNotEqual(saved["workspaceHash"], state["workspaceHash"])
        for old, current in zip(before[0]["players"], saved["tournament"]["players"]):
            if old["id"] in {"b", "d"}:
                self.assertEqual(current, old)
            self.assertEqual(current["results"][0], old["results"][0])
        assessment = self.request("/api/confidence", {})["confidence"]
        self.assertEqual(assessment["targetRound"], 3)
        self.assertEqual(assessment["factors"]["missingResults"]["outcomeCombinations"], 3)
        self.request("/api/pairings/results/preview", {
            "expectedHash": state["workspaceHash"], "round": 2,
            "results": [{"whiteId": "b", "blackId": "d", "result": "W"}]}, 400)
        final_preview = self.request("/api/pairings/results/preview", {
            "expectedHash": saved["workspaceHash"], "round": 2,
            "results": [{"whiteId": "b", "blackId": "d", "result": "W"}]})
        final = self.request("/api/pairings/edit/apply", {"previewId": final_preview["previewId"]})
        self.assertEqual(final["tournament"]["completedRounds"], 2)
        self.assertEqual(final["forecast"]["round"], 3)

    def test_partial_projection_returns_ranked_condition_routes_with_missing_participation(self):
        current=deepcopy(self.store.tournament)
        current["tracking"]["focusPlayerId"]="a"
        for player in current["players"]:
            if player["id"] in {"a","c"}:
                player["results"][1].update(result="W" if player["id"]=="a" else "L",played=True)
        current["players"].append({"id":"e","name":"E","rating":1500,"active":True,
            "results":[{"round":1,"opponentId":None,"color":None,"result":"HBYE","played":False}]})
        self.store.apply(current,RULES,replace_workspace=True)
        before=deepcopy(self.store.tournament),self.store.path.read_bytes()
        response=self.request("/api/confidence",{"expectedWorkspaceHash":self.store.state()["workspaceHash"]})["confidence"]
        self.assertEqual(response["targetRound"],3)
        self.assertGreater(response["scenarios"]["usable"],0)
        self.assertEqual(response["projection"]["unknownParticipation"][0]["playerId"],"e")
        focus=next(p for p in response["players"] if p["playerId"]=="a")
        self.assertTrue(focus["opponents"])
        for opponent in focus["opponents"]:
            self.assertTrue(opponent["conditions"])
            for route in opponent["conditions"]:
                self.assertIn('participation:2:e',route["eventChoices"])
                self.assertTrue(all({row['whiteId'],row['blackId']}=={'b','d'} for row in route['results']))
        self.assertEqual((self.store.tournament,self.store.path.read_bytes()),before)
