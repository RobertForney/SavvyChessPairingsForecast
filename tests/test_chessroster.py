"""Independent synthetic public-report fixtures; no tournament outcome fitting."""
from copy import deepcopy
import json
import unittest
from app.chessroster import parse_chessroster, extract_public_data, available_sections, is_chessroster_url, _byes

def player(name,member,rating="1700",byes=""):
    return {"id":"reg-"+member,"name":name,"playerId":member,"uscfLink":"https://ratings.uschess.org/player/"+member,"rating":rating,"byes":byes}

def section(index=0,name="Open",members=("11111111","22222222"),names=("Ada One","Ben Two")):
    regs=[player(names[0],members[0]),player(names[1],members[1],"1600")]
    wall=[]
    for i,r in enumerate(regs):
        wall.append({**r,"id":"wall-"+str(i+1),"pairNum":i+1,"score":1.5 if i==0 else .5,"rounds":[
            {"opponent":2 if i==0 else 1,"color":"W" if i==0 else "B","result":"W" if i==0 else "L","cumulative":1 if i==0 else 0},
            {"opponent":2 if i==0 else 1,"color":"B" if i==0 else "W","result":"D","cumulative":1.5 if i==0 else .5}]})
    board={"id":"pairing-1","round":1,"board":1,"whitePairNum":1,"whiteName":names[0],"whiteResult":"W","blackPairNum":2,"blackName":names[1],"blackResult":"L","result":"1-0","isBye":False}
    return {"sectionIndex":index,"sectionName":name,"roundsPaired":2,"roundsPlayed":2,"isFinal":True,"registrations":regs,"wallChart":wall,"pairings":[board],"standings":[{**r,"score":1.5 if i==0 else .5,"place":i+1,"rounds":["W 2","D 2"]} for i,r in enumerate(regs)]}

def payload(sections=None):
    return {"tournamentId":"public-test","tournamentName":"Independent City Swiss","reportVersion":"v1","options":{"uscf_ids":True},"sections":sections or [section()]}

def html(p):
    flight='0:["$","Report",null,{"initialData":'+json.dumps(p)+'}]\n'
    return ('<html><script>self.__next_f.push('+json.dumps([1,flight])+');</script></html>').encode()

class ChessRosterTests(unittest.TestCase):
    def test_no_bye_sentinel_in_registration_and_wall_rows_all_report_modes(self):
        for value in (None,"","   ","None"," none ","NONE"):
            for mode in ("registration","standings","pairings"):
                with self.subTest(value=value,mode=mode):
                    source=payload([section(index=3,name="Open(2100+)")])
                    for row in source["sections"][0]["registrations"]+source["sections"][0]["wallChart"]:
                        row["byes"]=value
                    url=f"https://www.chessroster.com/tournaments/public-test/reports?section=3&reportType={mode}&round=1"
                    imported=parse_chessroster(html(source),source_url=url)
                    self.assertTrue(all(not p.get("scheduledByes") for p in imported["players"]))
                    if mode!="registration":
                        self.assertEqual(imported["completedRounds"],1)
                        self.assertTrue(all(r["round"]==1 for p in imported["players"] for r in p["results"]))
                        self.assertTrue(all("reportedScore" not in p for p in imported["players"]))

    def test_descriptive_byes_preserve_awards_and_legacy_format(self):
        for text,expected in (("Half-point: round 1",[{"round":1,"points":.5}]),
                ("Half-point: rounds 1, 3",[{"round":1,"points":.5},{"round":3,"points":.5}]),
                (" Zero-point: rounds 2, 4 ",[{"round":2,"points":0},{"round":4,"points":0}]),
                ("1,3z",[{"round":1,"points":.5},{"round":3,"points":0}])):
            with self.subTest(text=text):
                self.assertEqual(_byes(text),expected)
                for mode in ("registration","standings","pairings"):
                    source=payload()
                    source["sections"][0]["registrations"][0]["byes"]=text
                    source["sections"][0]["wallChart"][0]["byes"]="None"
                    imported=parse_chessroster(html(source),report_type=mode,round_filter=1)
                    self.assertEqual(imported["players"][0]["scheduledByes"],expected)

    def test_none_cannot_hide_malformed_or_duplicate_bye_lists(self):
        invalid=("None,3","1,None","Nonez","1,","1,,3","1,1","1,1z","0","51",
                 "Half-point: rounds 1, 1","Half-point: round 51","Half-point: rounds 1, None",
                 "Half-point: round 1z","Zero-point: rounds 2, 2","Half-point: round 1; nonsense",
                 "Full-point: round 2",True,3,[],{})
        for value in invalid:
            with self.subTest(value=value),self.assertRaises(ValueError):
                _byes(value)

    def test_current_pairings_link_imports_history_through_explicit_cutoff(self):
        for report in ("current-pairings", "currentPairings"):
            tournament = parse_chessroster(html(payload()), source_url=f"https://www.chessroster.com/tournaments/public-test/reports?section=0&reportType={report}", round_filter=1)
            self.assertEqual(tournament["feed"]["reportType"], "pairings")
            self.assertEqual(tournament["completedRounds"], 1)
            self.assertTrue(all(r["round"]==1 for p in tournament["players"] for r in p["results"]))
            self.assertTrue(all("reportedScore" not in p for p in tournament["players"]))

    def test_registration_preserves_ratings_memberships_and_requested_bye_points(self):
        p=payload()
        p["sections"][0]["registrations"][0].update(rating="unr.",byes="1,3z")
        t=parse_chessroster(html(p),report_type="registration")
        a=t["players"][0]
        self.assertEqual((a["id"],a["usChessId"],a["rating"]),("11111111","11111111",0))
        self.assertEqual(a["scheduledByes"],[{"round":1,"points":.5},{"round":3,"points":0}])
        self.assertFalse(a["results"])
        self.assertNotIn("pairingNumber",a)
        self.assertTrue(any("assigned pairing ratings" in w for w in t["warnings"]))

    def test_registration_is_invariant_to_published_outcomes_and_final_counters(self):
        original=payload()
        changed=deepcopy(original)
        for s in changed["sections"]:
            s.update(pairings=[False],currentPairings=[False],wallChart="not even a valid history",standings=None,
                     roundsPlayed=49,roundsPaired=50,isFinal=False,results={"future":"must not leak"})
        changed["reportVersion"]="different-public-snapshot"
        a=parse_chessroster(html(original),report_type="registration")
        b=parse_chessroster(html(changed),report_type="registration")
        for key in ("players","completedRounds","rounds","sourceSettings","feed","warnings"):
            self.assertEqual(a[key],b[key],key)
        self.assertEqual((a["completedRounds"],a["rounds"]),(0,50))

    def test_numeric_public_player_id_without_membership_link_is_not_federation_id(self):
        p=payload()
        for row in p["sections"][0]["registrations"]: row.pop("uscfLink")
        t=parse_chessroster(html(p),report_type="registration")
        self.assertTrue(all("usChessId" not in row for row in t["players"]))
        self.assertNotIn("profile",t["feed"].get("assumedSetup",{}))

    def test_conflicting_explicit_membership_link_is_rejected(self):
        p=payload()
        p["sections"][0]["registrations"][0]["uscfLink"]="https://ratings.uschess.org/player/99999999"
        with self.assertRaisesRegex(ValueError,"disagree"):
            parse_chessroster(html(p),report_type="registration")

    def test_unique_schedule_family_excludes_merged_union(self):
        first=section(0,"Open 4-Day")
        second=section(1,"Open 3-Day",("33333333","44444444"),("Cora Three","Dan Four"))
        merged=section(2,"Merged Open")
        merged["registrations"]=first["registrations"]+second["registrations"]
        t=parse_chessroster(html(payload([first,second,merged])),report_type="registration")
        self.assertEqual((t["section"],len(t["players"])),("Open",4))
        self.assertEqual({r["schedule"] for r in t["players"]},{"Open 4-Day","Open 3-Day"})
        self.assertEqual(t["sourceSettings"]["schedulePolicyUntilRound"],1)
        self.assertEqual(t["feed"]["poolPolicyScope"],{"throughRound":1,"unconfirmedMerge":True})
        self.assertEqual(t["feed"]["assumedSetup"],{"profile":"us-chess","schedulePolicy":"separate"})

    def test_round_one_pairings_auto_select_independent_schedule_family(self):
        sections=[section(0,"Open 4-Day"),section(1,"Open 3-Day",("33333333","44444444"),("Cora Three","Dan Four")),section(2,"Merged Open")]
        t=parse_chessroster(html(payload(sections)),report_type="pairings",round_filter=1)
        self.assertEqual(len(t["players"]),4)
        self.assertTrue(all(len(p["results"])==1 for p in t["players"]))

    def test_overlapping_leaf_rosters_are_rejected(self):
        p=payload([section(0,"Open 4-Day"),section(1,"Open 3-Day")])
        with self.assertRaisesRegex(ValueError,"overlap"):
            parse_chessroster(html(p),report_type="registration")

    def test_ambiguous_all_round_pairings_require_a_section(self):
        p=payload([section(0,"Open 4-Day"),section(1,"Open 3-Day")])
        with self.assertRaisesRegex(ValueError,"Choose one"):
            parse_chessroster(html(p),report_type="pairings")

    def test_url_query_selects_report_and_section(self):
        p=payload([section(0,"U1600"),section(1,"U2000",("33333333","44444444"))])
        t=parse_chessroster(html(p),source_url="https://www.chessroster.com/tournaments/public-test/reports?reportType=registration&section=1")
        self.assertEqual(t["section"],"U2000")
        self.assertFalse(any(row["results"] for row in t["players"]))
        self.assertEqual(len(available_sections(html(p))),2)

    def test_pending_board_imports_reciprocal_opponents_and_colors(self):
        p=payload()
        s=p["sections"][0]
        s["wallChart"]=[]
        s["pairings"][0].update(whiteResult="",blackResult="",result="")
        t=parse_chessroster(html(p),report_type="pairings",round_filter=1)
        a,b=t["players"]
        self.assertEqual(a["results"],[{"round":1,"opponentId":b["id"],"color":"W","result":"UNPLAYED","played":False}])
        self.assertEqual(b["results"][0]["color"],"B")
        self.assertEqual(b["results"][0]["opponentId"],a["id"])
        self.assertEqual(t["completedRounds"],0)

    def test_round_filter_does_not_import_future_scores_or_results(self):
        t=parse_chessroster(html(payload()),report_type="pairings",round_filter=1)
        self.assertEqual(t["completedRounds"],1)
        self.assertTrue(all(len(p["results"])==1 and "reportedScore" not in p for p in t["players"]))
        self.assertFalse(t["feed"]["roundsKnown"])
        self.assertEqual(t["rounds"],50)

    def test_standings_without_wall_chart_retains_totals_without_guessing_rank_opponents(self):
        p=payload()
        p["sections"][0]["wallChart"]=[]
        t=parse_chessroster(html(p),report_type="standings")
        self.assertEqual([r["reportedScore"] for r in t["players"]],[1.5,.5])
        self.assertTrue(all(not r["results"] and "pairingNumber" not in r for r in t["players"]))
        self.assertEqual(t["completedRounds"],0)

    def test_board_wall_result_conflict_is_rejected(self):
        p=payload()
        p["sections"][0]["pairings"][0].update(whiteResult="L",blackResult="W",result="0-1")
        with self.assertRaisesRegex(ValueError,"results disagree"):
            parse_chessroster(html(p),report_type="pairings")

    def test_nonliteral_script_is_not_executed_or_accepted(self):
        with self.assertRaisesRegex(ValueError,"no single supported"):
            extract_public_data(b"<script>self.__next_f.push([1, eval('danger')]);</script>")

    def test_invalid_bye_or_round_filter_is_rejected(self):
        p=payload()
        p["sections"][0]["registrations"][0]["byes"]="1,5x"
        with self.assertRaisesRegex(ValueError,"requested-bye"):
            parse_chessroster(html(p),report_type="registration")
        with self.assertRaisesRegex(ValueError,"round filter"):
            parse_chessroster(html(payload()),report_type="pairings",round_filter=True)

    def test_host_and_path_detection_is_scoped_to_public_reports(self):
        self.assertTrue(is_chessroster_url("https://www.chessroster.com/tournaments/id/reports"))
        self.assertFalse(is_chessroster_url("https://evil.example/tournaments/id/reports"))
        self.assertFalse(is_chessroster_url("https://www.chessroster.com/account"))


    def test_current_pairings_numeric_result_codes_preserve_zero_losses(self):
        cases=[(1,0,"W","L"),("1","0","W","L"),("½","½","D","D"),("0.5","0.5","D","D"),("1/2","1/2","D","D"),("=","=","D","D")]
        for white,black,wanted_w,wanted_b in cases:
            with self.subTest(white=white,black=black):
                p=payload()
                s=p["sections"][0]
                s["wallChart"]=[]
                b=s["pairings"].pop()
                b.update(whiteResult=white,blackResult=black,result="")
                s["currentPairings"]=[b]
                t=parse_chessroster(html(p),report_type="pairings",round_filter=1)
                self.assertEqual([x["results"][0]["result"] for x in t["players"]],[wanted_w,wanted_b])

    def test_forfeits_never_create_played_colors(self):
        p=payload()
        s=p["sections"][0]
        s["wallChart"][0]["rounds"][0].update(result="X",color="W")
        s["wallChart"][1]["rounds"][0].update(result="F",color="B")
        s["pairings"][0].update(whiteResult="X",blackResult="F")
        t=parse_chessroster(html(p),report_type="pairings",round_filter=1)
        for player_ in t["players"]:
            record=player_["results"][0]
            self.assertIsNone(record["color"])
            self.assertFalse(record["played"])
            self.assertIsNotNone(record["opponentId"])

    def test_bye_board_cannot_silently_override_wall_game(self):
        p=payload()
        p["sections"][0]["pairings"][0].update(isBye=True,blackPairNum="",blackName="H - Half-bye")
        with self.assertRaisesRegex(ValueError,"bye and wall-chart"):
            parse_chessroster(html(p),report_type="pairings",round_filter=1)

    def test_bye_board_and_wall_bye_points_must_agree(self):
        p=payload()
        s=p["sections"][0]
        s["wallChart"][0]["rounds"][0].update(result="H",opponent="Bye",color="")
        s["pairings"][0].update(isBye=True,blackPairNum="",blackName="B - Bye")
        with self.assertRaisesRegex(ValueError,"bye and wall-chart"):
            parse_chessroster(html(p),report_type="pairings",round_filter=1)

    def test_forfeit_bye_style_rows_require_known_wall_opponents_and_matching_codes(self):
        p=payload()
        s=p["sections"][0]
        s["wallChart"][0]["rounds"][0].update(result="X",color="-")
        s["wallChart"][1]["rounds"][0].update(result="F",color="-")
        board=deepcopy(s["pairings"][0])
        board.update(isBye=True,blackPairNum="",blackName="X - Forfeit win",whiteResult="",blackResult="",result="")
        other=deepcopy(board)
        other.update(whitePairNum=2,whiteName="Ben Two",blackName="F - Forfeit loss")
        s["pairings"]=[board,other]
        t=parse_chessroster(html(p),report_type="pairings",round_filter=1)
        self.assertEqual([x["results"][0]["result"] for x in t["players"]],["FORFEIT_WIN","FORFEIT_LOSS"])
        self.assertTrue(all(x["results"][0]["color"] is None for x in t["players"]))
        s["wallChart"]=[]
        with self.assertRaisesRegex(ValueError,"forfeit row needs"):
            parse_chessroster(html(p),report_type="pairings",round_filter=1)

    def test_unknown_nonempty_wall_opponent_cannot_disappear_as_pending(self):
        p=payload()
        p["sections"][0]["wallChart"][0]["rounds"][0].update(result="",opponent="unrecognized person")
        with self.assertRaisesRegex(ValueError,"unknown source opponent"):
            parse_chessroster(html(p),report_type="standings",round_filter=1)

    def test_payload_must_match_requested_tournament(self):
        with self.assertRaisesRegex(ValueError,"different tournament"):
            parse_chessroster(html(payload()),report_type="registration",source_url="https://www.chessroster.com/tournaments/another-event/reports")

if __name__=="__main__":
    unittest.main()

