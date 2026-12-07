"""Safe source updates preserve reviewed results and reject stale writes."""
from copy import deepcopy
import unittest

from app.feeds import preview_feed, snapshot_hash
from app.follow import new_follow
from app.pairing import DEFAULT_RULES
import test_confidence_server as server_tests


def fixture(pending=True):
    event=new_follow({"name":"Stream Open","rounds":4,"profile":"us-chess","firstRoundColor":"W","schedulePolicy":"single"})
    event["players"]=[{"id":i,"name":i.upper(),"rating":1900-n*100,"active":True,"results":[]} for n,i in enumerate("abcd")]
    for white,black in [("a","b"),("c","d")]:
        for who,opponent,color,code in [(white,black,"W","UNPLAYED" if pending else "W"),(black,white,"B","UNPLAYED" if pending else "L")]:
            next(p for p in event["players"] if p["id"]==who)["results"].append({"round":1,"opponentId":opponent,"color":color,"result":code,"played":not pending})
    event["completedRounds"]=0 if pending else 1
    return event


class AutoFollowTests(unittest.TestCase):
    setUpClass=classmethod(server_tests.ConfidenceServerTests.setUpClass.__func__)
    tearDownClass=classmethod(server_tests.ConfidenceServerTests.tearDownClass.__func__)
    request=server_tests.ConfidenceServerTests.request

    def setUp(self):
        self.store.follow_previews.clear()
        self.store.apply(fixture(),DEFAULT_RULES,replace_workspace=True)

    def preview(self,incoming):
        return self.request("/api/follow/preview",{"tournament":incoming})

    def test_partial_finalization_streams_and_preserves_other_board(self):
        incoming=fixture()
        for p in incoming["players"][:2]:p["results"][0].update(result="W" if p["id"]=="a" else "L",played=True)
        before=self.store.path.read_bytes();preview=self.preview(incoming)
        self.assertTrue(preview["autoApplySafe"],preview["autoApplyReasons"])
        self.assertTrue(preview["summary"]["corrections"])
        self.assertEqual(self.store.path.read_bytes(),before)
        saved=self.request("/api/follow/apply",{"previewId":preview["previewId"],"automatic":True})
        self.assertEqual(saved["tournament"]["completedRounds"],0)
        self.assertEqual([p["results"][0]["result"] for p in saved["tournament"]["players"]],["W","L","UNPLAYED","UNPLAYED"])

    def test_complete_new_round_assignments_are_safe(self):
        current=fixture(False);self.store.apply(current)
        incoming=deepcopy(current)
        for white,black in [("a","c"),("b","d")]:
            for who,other,color in [(white,black,"W"),(black,white,"B")]:
                next(p for p in incoming["players"] if p["id"]==who)["results"].append({"round":2,"opponentId":other,"color":color,"result":"UNPLAYED","played":False})
        preview=self.preview(incoming)
        self.assertTrue(preview["autoApplySafe"],preview["autoApplyReasons"])
        saved=self.request("/api/follow/apply",{"previewId":preview["previewId"],"automatic":True})
        self.assertEqual(saved["tournament"]["completedRounds"],1)
        self.assertTrue(all(len(p["results"])==2 for p in saved["tournament"]["players"]))

    def test_known_result_changes_require_review_and_server_rechecks_safety(self):
        current=fixture(False);self.store.apply(current)
        incoming=deepcopy(current)
        for p in incoming["players"][:2]:p["results"][0]["result"]="D"
        preview=self.preview(incoming);self.assertFalse(preview["autoApplySafe"])
        before=self.store.path.read_bytes()
        self.store.follow_previews[preview["previewId"]][1]["autoApplySafe"]=True
        error=self.request("/api/follow/apply",{"previewId":preview["previewId"],"automatic":True},409)
        self.assertEqual(error["code"],"SOURCE_REVIEW_REQUIRED");self.assertEqual(self.store.path.read_bytes(),before)
        saved=self.request("/api/follow/apply",{"previewId":preview["previewId"]})
        self.assertEqual(saved["tournament"]["players"][0]["results"][0]["result"],"D")

    def test_changed_colors_coverage_ratings_requests_and_setup_need_review(self):
        for defect in ["colors","coverage","rating","bye","roster"]:
            incoming=fixture()
            if defect=="colors":
                for p in incoming["players"][:2]:p["results"][0]["color"]="B" if p["id"]=="a" else "W"
            elif defect=="coverage":incoming["players"][0]["results"].append({"round":2,"opponentId":"c","color":"W","result":"UNPLAYED","played":False})
            elif defect=="rating":incoming["players"][0]["rating"]+=100
            elif defect=="bye":incoming["players"][0]["scheduledByes"]=[{"round":1,"points":.5}]
            else:incoming["players"].append({"id":"e","name":"New entry","rating":1200,"results":[]})
            with self.subTest(defect=defect):self.assertFalse(preview_feed(self.store.tournament,incoming)["autoApplySafe"])

    def test_stale_auto_preview_and_stale_analysis_never_write(self):
        preview=self.preview(fixture(False));changed=deepcopy(self.store.tournament);changed["tracking"]["focusPlayerId"]="a";self.store.apply(changed)
        before=self.store.path.read_bytes()
        self.request("/api/follow/apply",{"previewId":preview["previewId"],"automatic":True},409)
        self.request("/api/confidence",{"expectedWorkspaceHash":"older-workspace"},409)
        self.assertEqual(self.store.path.read_bytes(),before)
        self.assertEqual(snapshot_hash(self.store.tournament),self.store.state()["workspaceHash"])

    def test_old_pending_source_preserves_local_final_results(self):
        current=fixture(False);self.store.apply(current)
        preview=self.preview(fixture())
        self.assertTrue(preview["autoApplySafe"],preview["autoApplyReasons"])
        self.assertEqual(preview["summary"]["preservedRecords"],4)
        self.assertEqual([p["results"] for p in preview["tournament"]["players"]],[p["results"] for p in current["players"]])

    def test_focus_and_source_cutoff_can_be_changed_without_other_settings(self):
        before=deepcopy(self.store.tournament)
        saved=self.request("/api/follow/settings",{"focusPlayerId":"a","sourceRound":2})
        self.assertEqual(saved["tournament"]["tracking"]["focusPlayerId"],"a")
        self.assertEqual(saved["tournament"]["name"],before["name"])
        self.assertEqual(saved["tournament"]["players"],before["players"])
        cleared=self.request("/api/follow/settings",{"sourceRound":""})
        self.assertEqual(cleared["tournament"]["tracking"]["sourceRound"],"")


if __name__=="__main__":unittest.main()
