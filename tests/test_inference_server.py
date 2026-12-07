"""Historical rule learning is a preview; applying changes settings, never history."""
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
from app.pairing import DEFAULT_RULES
from app.server import Store, make_handler


class InferenceServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.store = Store(Path(cls.temp.name) / "inference.json")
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
        self.store.inference_previews.clear()
        event = new_follow({"name": "Observed Club Open", "rounds": 4, "profile": "us-chess",
                            "acceleration": "none", "schedulePolicy": "single"})
        event["players"] = [{"id": str(i), "name": f"Player {i}", "rating": 2100-i*100,
                             "pairingNumber": i, "results": []} for i in range(1, 5)]
        event["completedRounds"] = 1
        event["tracking"]["startingOrderKnown"] = True
        event["forecastSettings"] = {"ruleKnowledge": {key: "known" for key in DEFAULT_RULES},
                                    "ruleAlternatives": {"firstRoundColor": ["W", "B"]},
                                    "eventKnowledge": {"acceleration": "known"}}
        event["forecastSettings"]["ruleKnowledge"]["firstRoundColor"] = "assumed"
        for white, black, code in (("3", "1", "W"), ("2", "4", "D")):
            for identifier, opponent, color, result in ((white, black, "W", code), (black, white, "B", {"W": "L", "D": "D"}[code])):
                event["players"][int(identifier)-1]["results"].append({"round": 1, "opponentId": opponent,
                                                                     "color": color, "result": result, "played": True})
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

    def compare(self):
        preview = self.request("/api/inference", {})
        candidate = next(c for c in preview["candidates"] if c["rules"]["firstRoundColor"] == "B")
        return preview, candidate

    def test_preview_and_apply_preserve_history_and_announced_facts(self):
        before, saved = deepcopy(self.store.tournament), self.store.path.read_bytes()
        preview, candidate = self.compare()
        self.assertEqual(preview["roundsUsed"], [1])
        self.assertEqual(candidate["metrics"]["colorMatched"], 2)
        self.assertEqual(self.store.tournament, before)
        self.assertEqual(self.store.path.read_bytes(), saved)
        result = self.request("/api/inference/apply", {"previewId": preview["previewId"], "candidateId": candidate["id"]})
        self.assertEqual(result["rules"]["firstRoundColor"], "B")
        self.assertEqual(result["tournament"]["players"], before["players"])
        self.assertEqual(result["tournament"]["completedRounds"], 1)
        self.assertIsNone(result["tournament"]["tracking"]["firstRoundColor"])
        self.assertEqual(result["tournament"]["tracking"]["acceleration"], "none")
        self.assertEqual(result["tournament"]["forecastSettings"]["eventKnowledge"]["acceleration"], "known")
        self.assertEqual(result["tournament"]["tracking"]["inferredHypothesis"]["candidateId"], candidate["id"])
        self.assertEqual(Store(self.store.path).tournament, result["tournament"])
        self.request("/api/inference/apply", {"previewId": preview["previewId"], "candidateId": candidate["id"]}, 409)

    def test_stale_preview_cannot_override_new_results_or_settings(self):
        preview, candidate = self.compare()
        changed = deepcopy(self.store.tournament)
        changed["name"] = "Updated Event"
        self.store.apply(changed)
        saved = self.store.path.read_bytes()
        self.request("/api/inference/apply", {"previewId": preview["previewId"], "candidateId": candidate["id"]}, 409)
        self.assertEqual(self.store.path.read_bytes(), saved)

    def test_invalid_or_expired_suggestions_do_not_mutate_the_workspace(self):
        preview, candidate = self.compare()
        before = self.store.path.read_bytes()
        self.request("/api/inference/apply", {"previewId": preview["previewId"], "candidateId": "forged"}, 400)
        entry = self.store.inference_previews[preview["previewId"]]
        self.store.inference_previews[preview["previewId"]] = (entry[0]-1000, *entry[1:])
        self.request("/api/inference/apply", {"previewId": preview["previewId"], "candidateId": candidate["id"]}, 409)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.request("/api/inference", {"settings": {"maxRounds": 50}}, 400)

    def test_changed_event_during_comparison_and_managed_events_are_protected(self):
        def concurrent_change(*args, **kwargs):
            changed = deepcopy(self.store.tournament)
            changed["section"] = "Changed Section"
            self.store.apply(changed)
            return {"candidates": []}
        with patch("app.inference.infer_settings", side_effect=concurrent_change):
            self.request("/api/inference", {}, 409)
        self.assertFalse(self.store.inference_previews)
        self.request("/api/director/new", {"name": "Managed Event", "rounds": 3})
        before = self.store.path.read_bytes()
        self.request("/api/inference", {}, 400)
        self.assertEqual(before, self.store.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
