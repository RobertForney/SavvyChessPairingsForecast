"""Results-only updates never replace a partially entered round."""
from copy import deepcopy
import unittest

from app.feeds import snapshot_hash
from app.live_results import preview_result_edit
from app.pairing_edits import apply_pairing_edit


def event():
    players = [{"id": i, "name": i.upper(), "rating": 1600, "results": [], "publisherNote": i} for i in "abcde"]
    for rnd, a, b, outcome in [(1, "a", "b", "W"), (1, "c", "d", "W"),
                                (2, "a", "c", "UNPLAYED"), (2, "b", "d", "UNPLAYED")]:
        for who, other, color, code in [(a,b,"W",outcome),(b,a,"B","L" if outcome=="W" else outcome)]:
            next(p for p in players if p["id"]==who)["results"].append({"round":rnd,
                "opponentId":other,"color":color,"result":code,"played":code!="UNPLAYED","sourceRow":who+str(rnd)})
    players[-1]["results"] = [{"round":rnd,"opponentId":None,"color":None,"result":"HBYE","played":False} for rnd in [1,2]]
    players[-1]["scheduledByes"] = [{"round":2,"points":.5},{"round":4,"points":.5}]
    return {"name":"External event","rounds":5,"completedRounds":1,"players":players,
            "tracking":{"enabled":True},"sourceSettings":{"schedulePolicy":"single"}}


def body(t, result="W", all_boards=False):
    patches = [{"whiteId":"a","blackId":"c","result":result}]
    if all_boards:
        patches.append({"whiteId":"b","blackId":"d","result":"D"})
    return {"expectedHash":snapshot_hash(t),"round":2,"results":patches}


class LiveResultsTests(unittest.TestCase):
    def test_partial_preview_and_apply_preserve_untouched_data_and_audit_source(self):
        t=event(); before=deepcopy(t)
        preview=preview_result_edit(t,body(t))
        self.assertEqual(t,before)
        self.assertEqual(preview["tournament"]["completedRounds"],1)
        for old,new in zip(t["players"],preview["tournament"]["players"]):
            if old["id"] in {"b","d","e"}:
                self.assertEqual(new,old)
            self.assertEqual(new["results"][0],old["results"][0])
            self.assertEqual(new["publisherNote"],old["publisherNote"])
        rows=preview["tournament"]["players"]
        self.assertEqual(rows[0]["results"][1]["result"],"W")
        self.assertEqual(rows[2]["results"][1]["result"],"L")
        self.assertEqual(rows[0]["results"][1]["sourceRow"],"a2")
        self.assertFalse(preview["summary"]["requiresOutcomeReview"])
        self.assertEqual(preview["summary"]["cancelledRequests"],[])
        applied=apply_pairing_edit(t,preview)
        audit=applied["provenance"]["pairingCorrections"][0]
        self.assertEqual(audit["reason"],"Manually entered results")
        self.assertEqual({c["playerId"] for c in audit["changes"]},{"a","c"})

    def test_all_final_results_advance_round_without_dropping_future_records(self):
        t=event()
        for who,opponent,color in [("a","d","W"),("d","a","B")]:
            next(p for p in t["players"] if p["id"]==who)["results"].append({"round":3,"opponentId":opponent,"color":color,"result":"UNPLAYED","played":False})
        preview=preview_result_edit(t,body(t,all_boards=True))
        self.assertEqual(preview["tournament"]["completedRounds"],2)
        self.assertEqual(preview["tournament"]["players"][0]["results"][2],t["players"][0]["results"][2])

    def test_missing_current_participant_prevents_completion(self):
        t=event(); t["players"][-1]["results"].pop()
        self.assertEqual(preview_result_edit(t,body(t,all_boards=True))["tournament"]["completedRounds"],1)

    def test_invalid_previous_history_saves_facts_without_claiming_completion(self):
        t=event(); t["players"][-1]["results"].pop(0)
        preview=preview_result_edit(t,body(t,all_boards=True))
        self.assertEqual(preview["tournament"]["completedRounds"],1)
        self.assertTrue(any("history review" in warning for warning in preview["summary"]["warnings"]))
        self.assertEqual(preview["tournament"]["players"][0]["results"][1]["result"],"W")

    def test_stale_duplicate_wrong_encounter_and_malformed_batches_rejected(self):
        t=event(); before=deepcopy(t)
        variants=[]
        stale=body(t);stale["expectedHash"]="old";variants.append(stale)
        duplicate=body(t);duplicate["results"]*=2;variants.append(duplicate)
        wrong=body(t);wrong["results"][0]["blackId"]="b";variants.append(wrong)
        malformed=body(t);malformed["results"][0]["opponentId"]="c";variants.append(malformed)
        extras=body(t);extras["byes"]=[];variants.append(extras)
        for value in variants:
            with self.subTest(body=value),self.assertRaises(ValueError):
                preview_result_edit(t,value)
            self.assertEqual(t,before)

    def test_unknown_conflicting_or_reversed_colors_never_guessed(self):
        for kind in ["missing","conflicting","reversed"]:
            t=event(); row=t["players"][0]["results"][1]
            if kind=="missing":row["color"]=None
            if kind=="conflicting":row["assignedColor"]="B"
            if kind=="reversed":row["color"]="B"
            with self.subTest(kind=kind),self.assertRaises(ValueError):preview_result_edit(t,body(t))

    def test_nonreciprocal_or_duplicate_published_rows_rejected(self):
        for kind in ["opponent","duplicate"]:
            t=event()
            if kind=="opponent":t["players"][2]["results"][1]["opponentId"]="b"
            else:t["players"][0]["results"].append(deepcopy(t["players"][0]["results"][1]))
            with self.subTest(kind=kind),self.assertRaises(ValueError):preview_result_edit(t,body(t))

    def test_known_outcome_correction_requires_acknowledgement_and_cannot_clear_completed(self):
        t=apply_pairing_edit(event(),preview_result_edit(event(),body(event(),all_boards=True)))
        preview=preview_result_edit(t,body(t,result="L"))
        self.assertTrue(preview["summary"]["requiresOutcomeReview"])
        with self.assertRaisesRegex(ValueError,"acknowledge"):apply_pairing_edit(t,preview)
        changed=apply_pairing_edit(t,preview,True)
        self.assertEqual(changed["players"][0]["results"][1]["result"],"L")
        with self.assertRaisesRegex(ValueError,"completed round"):preview_result_edit(t,body(t,result="UNPLAYED"))

    def test_forfeit_keeps_known_assignment_for_later_played_correction(self):
        t=event(); preview=preview_result_edit(t,body(t,result="FORFEIT_WIN"))
        saved=apply_pairing_edit(t,preview)
        for index,color in [(0,"W"),(2,"B")]:
            row=saved["players"][index]["results"][1]
            self.assertIsNone(row["color"]);self.assertFalse(row["played"]);self.assertEqual(row["assignedColor"],color)
        preview=preview_result_edit(saved,body(saved,result="D"))
        self.assertTrue(preview["summary"]["requiresOutcomeReview"])
        changed=apply_pairing_edit(saved,preview,True)
        self.assertEqual(changed["players"][0]["results"][1]["color"],"W")
        self.assertEqual(changed["players"][2]["results"][1]["color"],"B")

    def test_scheduled_requests_are_not_cancelled_by_result_entry(self):
        t=event();t["players"][0]["scheduledByes"]=[{"round":2,"points":.5}]
        preview=preview_result_edit(t,body(t))
        self.assertEqual(preview["summary"]["cancelledRequests"],[])
        self.assertEqual(preview["tournament"]["players"][0]["scheduledByes"],t["players"][0]["scheduledByes"])

    def test_noop_and_managed_events_rejected(self):
        t=event()
        with self.assertRaisesRegex(ValueError,"No results changed"):preview_result_edit(t,body(t,result="UNPLAYED"))
        t["managed"]={"enabled":True}
        with self.assertRaisesRegex(ValueError,"Run tournament"):preview_result_edit(t,body(t))


if __name__=="__main__":unittest.main()
