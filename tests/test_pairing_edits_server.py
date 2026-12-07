"""Manual external-round corrections through the public application API."""
from copy import deepcopy
import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from app.follow import new_follow
from app.pairing import DEFAULT_RULES
from app.server import Store, make_handler


def source_event():
    t = new_follow({"name": "External Swiss", "rounds": 5, "profile": "us-chess", "acceleration": "none", "schedulePolicy": "single", "firstRoundColor": "W"})
    t["players"] = [{"id": i, "name": i.upper(), "rating": 1800-n*100, "pairingNumber": n+1, "results": []} for n, i in enumerate("abcd")]
    for a,b in [("a","b"),("c","d")]:
        for who,other,color,result in [(a,b,"W","W"),(b,a,"B","L")]:
            next(p for p in t["players"] if p["id"] == who)["results"] = [{"round":1,"opponentId":other,"color":color,"result":result,"played":True}]
    t["completedRounds"] = 1
    return t


def correction():
    return {"round":1,"reason":"Director corrected the boards","boards":[{"whiteId":"a","blackId":"d","result":"UNPLAYED"},{"whiteId":"c","blackId":"b","result":"UNPLAYED"}],"byes":[]}


class PairingEditsServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.store = Store(Path(cls.temp.name)/"workspace.json")
        handler = make_handler(cls.store); handler.log_message = lambda *args: None
        cls.httpd = ThreadingHTTPServer(("127.0.0.1",0),handler)
        cls.worker = threading.Thread(target=cls.httpd.serve_forever,daemon=True); cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close(); cls.worker.join(timeout=5); cls.temp.cleanup()

    def setUp(self):
        self.store.pairing_edit_previews.clear()
        self.store.apply(source_event(),DEFAULT_RULES,replace_workspace=True)

    def request(self,path,body,expected=200):
        connection=http.client.HTTPConnection("127.0.0.1",self.httpd.server_port,timeout=15)
        try:
            connection.request("POST",path,json.dumps(body),{"Content-Type":"application/json"})
            response=connection.getresponse(); data=json.loads(response.read())
            self.assertEqual(response.status,expected,(path,data)); return data
        finally: connection.close()

    def preview(self,body=None):
        return self.request("/api/pairings/edit/preview",body or correction())

    def test_preview_is_read_only_and_apply_requires_review_then_persists(self):
        before=deepcopy(self.store.tournament),self.store.path.read_bytes()
        preview=self.preview()
        self.assertEqual((self.store.tournament,self.store.path.read_bytes()),before)
        self.assertTrue(preview["summary"]["requiresOutcomeReview"])
        self.request("/api/pairings/edit/apply",{"previewId":preview["previewId"]},400)
        response=self.request("/api/pairings/edit/apply",{"previewId":preview["previewId"],"confirmOutcomeReview":True})
        self.assertEqual(response["tournament"]["players"][0]["results"][0]["opponentId"],"d")
        self.assertEqual(response["tournament"]["players"][0]["results"][0]["result"],"UNPLAYED")
        self.assertEqual(Store(self.store.path).tournament,response["tournament"])
        self.assertEqual(len(response["tournament"]["provenance"]["pairingCorrections"]),1)
        self.request("/api/pairings/edit/apply",{"previewId":preview["previewId"],"confirmOutcomeReview":True},409)

    def test_stale_preview_cannot_replace_newer_workspace(self):
        preview=self.preview(); newer=deepcopy(self.store.tournament); newer["name"]="Changed after preview"
        self.store.apply(newer)
        error=self.request("/api/pairings/edit/apply",{"previewId":preview["previewId"],"confirmOutcomeReview":True},400)
        self.assertIn("workspace changed",error["error"])
        self.assertEqual(self.store.tournament["name"],newer["name"])

    def test_expired_and_unknown_preview_rejected(self):
        preview=self.preview(); stamp,data=self.store.pairing_edit_previews[preview["previewId"]]
        self.store.pairing_edit_previews[preview["previewId"]]=(time.monotonic()-901,data)
        for identifier in [preview["previewId"],"unknown"]:
            self.request("/api/pairings/edit/apply",{"previewId":identifier,"confirmOutcomeReview":True},409)

    def test_managed_workspace_rejects_preview_and_apply(self):
        preview=self.preview(); self.store.tournament["managed"]={"enabled":True}
        error=self.request("/api/pairings/edit/preview",correction(),400)
        self.assertIn("Run tournament",error["error"])
        self.request("/api/pairings/edit/apply",{"previewId":preview["previewId"],"confirmOutcomeReview":True},400)

    def test_changed_opponent_cannot_inherit_a_win(self):
        body=correction(); body["boards"][0]["result"]="W"
        error=self.request("/api/pairings/edit/preview",body,400)
        self.assertIn("cannot inherit",error["error"])

    def test_request_cancellation_review_is_required_even_when_game_unchanged(self):
        t=deepcopy(self.store.tournament); t["players"][0]["scheduledByes"]=[{"round":1,"points":.5},{"round":4,"points":.5}]
        self.store.apply(t)
        body={"round":1,"reason":"TD cancelled prior bye","boards":[{"whiteId":"a","blackId":"b","result":"W"},{"whiteId":"c","blackId":"d","result":"W"}],"byes":[]}
        preview=self.preview(body)
        self.assertEqual(preview["summary"]["changedPlayers"],0)
        self.assertEqual(len(preview["summary"]["cancelledRequests"]),1)
        self.request("/api/pairings/edit/apply",{"previewId":preview["previewId"]},400)
        response=self.request("/api/pairings/edit/apply",{"previewId":preview["previewId"],"confirmOutcomeReview":True})
        self.assertEqual(response["tournament"]["players"][0]["scheduledByes"],[{"round":4,"points":.5}])
        self.assertEqual(len(response["tournament"]["provenance"]["pairingCorrections"][0]["cancelledRequests"]),1)

    def test_preview_cache_is_bounded(self):
        first=self.preview()["previewId"]
        for _ in range(10):self.preview()
        self.assertEqual(len(self.store.pairing_edit_previews),10)
        self.request("/api/pairings/edit/apply",{"previewId":first,"confirmOutcomeReview":True},409)


if __name__=="__main__":unittest.main()
