"""Read-only sensitivity analysis through the same API as live forecasts."""
from copy import deepcopy
import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from app.follow import new_follow
from app.dutch import availability
from app.pairing import DEFAULT_RULES
from app.server import Store, make_handler


class ConfidenceServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.store = Store(Path(cls.temp.name) / "forecast.json")
        handler = make_handler(cls.store)
        handler.log_message = lambda *args: None
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.worker = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.worker.join(timeout=5)
        cls.temp.cleanup()

    def setUp(self):
        event = new_follow({"name": "Sensitivity Open", "rounds": 4, "profile": "us-chess",
                            "firstRoundColor": "W", "acceleration": "none", "schedulePolicy": "single"})
        event["players"] = [{"id": str(i), "name": f"Player {i}", "rating": 2100-i*100,
                             "pairingNumber": i, "results": []} for i in range(1, 5)]
        event["tracking"]["startingOrderKnown"] = True
        event["forecastSettings"] = {"ruleKnowledge": {key: "known" for key in DEFAULT_RULES},
                                      "ruleAlternatives": {"firstRoundColor": ["W", "B"]}}
        event["forecastSettings"]["ruleKnowledge"]["firstRoundColor"] = "assumed"
        self.store.apply(event, DEFAULT_RULES, replace_workspace=True)

    def request(self, path, body=None, expected=200):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=20)
        try:
            connection.request("POST" if body is not None else "GET", path,
                               json.dumps(body) if body is not None else None, {"Content-Type": "application/json"})
            response = connection.getresponse()
            data = json.loads(response.read())
            self.assertEqual(response.status, expected, data)
            return data
        finally:
            connection.close()

    def test_catalog_and_saved_hypotheses_available_to_both_views(self):
        state = self.request("/api/state")
        self.assertEqual(state["ruleCatalog"], self.request("/api/rules"))
        self.assertEqual(set(state["ruleCatalog"]["profiles"]) & {"us-chess", "fide-dutch"}, {"us-chess", "fide-dutch"})
        updated = self.request("/api/follow/settings", {"rules": {"usColorMethod": "top-down"},
                 "forecastSettings": {"ruleKnowledge": {"usColorMethod": "assumed"},
                                      "ruleAlternatives": {"usColorMethod": ["look-ahead", "top-down"]}}})
        self.assertEqual(updated["rules"]["usColorMethod"], "top-down")
        self.assertEqual(Store(self.store.path).tournament["forecastSettings"], updated["tournament"]["forecastSettings"])

    def test_analysis_never_changes_evidence_rules_or_saved_workspace(self):
        before = deepcopy(self.store.tournament), deepcopy(self.store.rules), self.store.path.read_bytes()
        result = self.request("/api/confidence", {"inputHash": self.store.forecast["inputHash"],
                                                "rulesHash": self.store.forecast["rulesHash"]})
        self.assertEqual(result["confidence"]["method"], "scenario-stability")
        self.assertFalse(result["confidence"]["calibratedProbability"])
        self.assertEqual((self.store.tournament, self.store.rules, self.store.path.read_bytes()), before)
        self.assertEqual(self.request("/api/state")["forecast"]["confidence"], result["confidence"])

    def test_changed_inputs_reject_stale_analysis_and_new_forecast_clears_it(self):
        self.request("/api/confidence", {"inputHash": "older-forecast"}, 409)
        self.request("/api/confidence", {})
        self.assertIn("confidence", self.store.forecast)
        self.request("/api/forecast", {"rules": {**DEFAULT_RULES, "firstRoundColor": "B"}})
        self.assertNotIn("confidence", self.store.forecast)

    @unittest.skipUnless(availability()["available"], "Pinned native Dutch engine is not installed")
    def test_native_and_us_use_the_same_color_uncertainty_contract(self):
        for profile in ("us-chess", "fide-dutch"):
            with self.subTest(profile=profile):
                self.request("/api/follow/settings", {"profile": profile})
                if profile == "fide-dutch":
                    self.assertEqual(self.store.rules["pairingOrder"], "pairing-number")
                    self.assertEqual(self.store.rules["candidateCount"], 1)
                analysis = self.request("/api/confidence", {})["confidence"]
                self.assertEqual(analysis["status"], "quantified")
                self.assertEqual(analysis["scenarios"]["usable"], 2)
                for player in analysis["players"]:
                    self.assertEqual(player["opponentStabilityPercent"], 100)
                    self.assertEqual(player["assignmentStabilityPercent"], 50)

    def test_concurrent_result_or_setting_change_cannot_attach_old_confidence(self):
        def changed_during_analysis(*args, **kwargs):
            changed = deepcopy(self.store.tournament)
            changed["players"][0]["rating"] += 1
            self.store.apply(changed)
            return {"status": "quantified"}
        with patch("app.confidence.analyze_confidence", side_effect=changed_during_analysis):
            self.request("/api/confidence", {}, 409)
        self.assertNotIn("confidence", self.store.forecast)

    def test_unsupported_hypotheses_and_managed_rounds_cannot_bypass_validation(self):
        self.request("/api/confidence", {"forecastSettings": {"ruleAlternatives": {"profile": ["fake"]}}}, 400)
        self.request("/api/director/new", {"name": "Fixed Local Event", "rounds": 3})
        before = self.store.path.read_bytes()
        self.request("/api/confidence", {}, 400)
        self.assertEqual(before, self.store.path.read_bytes())

    def test_final_publication_clears_stale_confidence_without_error_or_saved_changes(self):
        event = deepcopy(self.store.tournament)
        for first, second in (('1', '2'), ('3', '4')):
            for identifier, opponent, color in ((first, second, 'W'), (second, first, 'B')):
                next(p for p in event['players'] if p['id'] == identifier)['results'].append(
                    {'round': 4, 'opponentId': opponent, 'color': color, 'result': 'UNPLAYED', 'played': False})
        self.store.apply(event)
        self.store.forecast['confidence'] = {'targetRound': 4, 'status': 'old'}
        saved = self.store.path.read_bytes()
        response = self.request('/api/confidence', {})
        self.assertIsNone(response['confidence'])
        self.assertEqual(response['status'], 'final-round-published')
        self.assertTrue(response['roundSummary']['finalRoundPublished'])
        self.assertFalse(response['roundSummary']['sectionComplete'])
        self.assertNotIn('confidence', self.store.forecast)
        self.assertEqual(saved, self.store.path.read_bytes())

    def test_explicit_already_published_target_cannot_bypass_future_round_policy(self):
        original = deepcopy(self.store.tournament)
        for published in (1, 4):
            with self.subTest(published=published):
                event = deepcopy(original)
                for first, second in (('1', '2'), ('3', '4')):
                    for identifier, opponent, color in ((first, second, 'W'), (second, first, 'B')):
                        next(p for p in event['players'] if p['id'] == identifier)['results'] = [
                            {'round': published, 'opponentId': opponent, 'color': color,
                             'result': 'UNPLAYED', 'played': False}]
                self.store.apply(event)
                saved = self.store.path.read_bytes()
                response = self.request('/api/confidence', {'targetRound': published}, 400)
                self.assertIn('already published', response['error'])
                self.assertNotIn('confidence', self.store.forecast)
                self.assertEqual(saved, self.store.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
