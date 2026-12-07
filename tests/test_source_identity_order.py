import unittest

from app.feeds import preview_feed
from app.follow import new_follow, workspace_forecast
from app.importers import normalize_tournament
from app.pairing import normalize_rules


class SourceIdentityOrderTests(unittest.TestCase):
    def current(self):
        return new_follow({"name": "Example", "rounds": 5, "profile": "us-chess", "schedulePolicy": "single"})

    def incoming(self, players):
        return normalize_tournament({"name": "Source", "rounds": 5, "players": players}, "source.json", "Test roster")

    def test_reordered_source_does_not_change_new_identity_or_rating_ties(self):
        players = [{"id": f"row-{i}", "usChessId": member, "name": member, "rating": 1800, "results": []}
                   for i, member in enumerate(["10000004", "10000002", "10000001", "10000003"])]
        a = preview_feed(self.current(), self.incoming(players))["tournament"]
        b = preview_feed(self.current(), self.incoming(list(reversed(players))))["tournament"]
        self.assertEqual({p["usChessId"]: p["id"] for p in a["players"]}, {p["usChessId"]: p["id"] for p in b["players"]})
        rules = normalize_rules({"profile": "us-chess"})
        assignments = lambda t: [(g["white"]["usChessId"], g["black"]["usChessId"]) for g in workspace_forecast(t, rules)["pairings"]]
        self.assertEqual(assignments(a), assignments(b))

    def test_matching_numeric_ids_from_different_federations_stay_distinct(self):
        result = preview_feed(self.current(), self.incoming([
            {"id": "one", "name": "US player", "rating": 1800, "usChessId": "12345678", "results": []},
            {"id": "two", "name": "FIDE player", "rating": 1700, "fideId": "12345678", "results": []},
        ]))["tournament"]
        self.assertEqual(len(result["players"]), 2)
        self.assertEqual({p["id"] for p in result["players"]}, {"12345678", "fide:12345678"})

    def test_unrelated_internal_id_collision_does_not_attach_history(self):
        current = self.current()
        current["players"] = [{"id": "12345678", "name": "Existing", "rating": 1600,
                               "usChessId": "87654321", "results": [{"round": 1, "result": "HBYE", "opponentId": None, "played": False}]}]
        result = preview_feed(current, self.incoming([
            {"id": "row", "name": "New", "rating": 1800, "usChessId": "12345678", "results": []},
        ]))["tournament"]
        old = next(p for p in result["players"] if p["name"] == "Existing")
        new = next(p for p in result["players"] if p["name"] == "New")
        self.assertEqual(old["id"], "12345678")
        self.assertEqual(len(old["results"]), 1)
        self.assertEqual(new["id"], "uscf:12345678")
        self.assertEqual(new["results"], [])
