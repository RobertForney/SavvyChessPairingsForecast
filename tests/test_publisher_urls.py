import unittest
from pathlib import Path
from unittest.mock import patch

from app.feeds import fetch_feed, parse_feed_bytes, preview_feed
from app.follow import new_follow, workspace_forecast
from app.kingregistration import fetch_kingregistration
from app.pairing import normalize_rules


EVENT_URL = "https://www.kingregistration.com/event/example-festival"
ENTRY_URL = "https://www.kingregistration.com/entrylist/example-festival"
EVENT = b'''<h2>Example Festival</h2><a href="/entrylist/example-festival">Entry List</a>
<div id="eventdescription"><p>Seven rounds.<br/>USCF classical-rated Swiss.</p>
<p>3-Day schedule: merge for Round 2.</p></div>'''
ENTRIES = b'''<h2>Example Festival Entry List</h2><a href="/event/example-festival">Tournament information</a>
<table><tr><th>Player Name</th><th>Rating</th><th>US Chess ID</th><th>Section</th><th>Byes</th></tr>
<tr><td>Ada</td><td>1800</td><td>10000001</td><td>Open 4-Day</td><td></td></tr>
<tr><td>Blair</td><td>1700</td><td>10000002</td><td>Open 4-Day</td><td></td></tr>
<tr><td>Casey</td><td>1600</td><td>10000003</td><td>Open 3-Day</td><td></td></tr>
<tr><td>Devon</td><td>1500</td><td>10000004</td><td>Open 3-Day</td><td></td></tr>
</table>'''


class PublisherURLTests(unittest.TestCase):
    def download(self, url, **kwargs):
        self.assertEqual(kwargs, {"allow_public": True, "max_age": 30})
        return {EVENT_URL: EVENT, ENTRY_URL: ENTRIES}[url], url, "text/html", False

    def test_event_url_follows_visible_entry_link(self):
        result = fetch_kingregistration(EVENT_URL, downloader=self.download)
        tournament = result["tournament"]
        self.assertEqual(len(tournament["players"]), 4)
        self.assertEqual(tournament["name"], "Example Festival")
        self.assertEqual(tournament["feed"]["announcedSetup"],
                         {"rounds": 7, "profile": "us-chess", "schedulePolicy": "merge", "mergeRound": 2})
        self.assertEqual(result["sourceUrl"], ENTRY_URL)
        self.assertTrue(all(not p["results"] for p in tournament["players"]))

    def test_url_router_and_review_merge_make_first_round(self):
        with patch("app.sources.fetch_source", side_effect=self.download):
            incoming = fetch_feed(EVENT_URL, report_type="registration")["tournament"]
        original = new_follow({"name": "Following a festival"})
        reviewed = preview_feed(original, incoming)
        self.assertEqual(len(original["players"]), 0)
        result = workspace_forecast(reviewed["tournament"], normalize_rules({"profile": "us-chess"}))
        self.assertEqual(result["status"], "ok", result.get("issues"))
        self.assertEqual(len(result["pairings"]), 2)
        self.assertEqual(reviewed["tournament"]["completedRounds"], 0)

    def test_direct_entry_url_discovers_event_context(self):
        result = fetch_kingregistration(ENTRY_URL, downloader=self.download)
        self.assertEqual(result["tournament"]["feed"]["announcedSetup"]["rounds"], 7)

    def test_missing_visible_entry_link_fails_without_guessing(self):
        with self.assertRaisesRegex(ValueError, "matching public entrylist link"):
            fetch_kingregistration(EVENT_URL, downloader=lambda *a, **k: (b"<h2>Event</h2>", EVENT_URL, "text/html", False))

    def test_external_entry_link_not_followed(self):
        with self.assertRaisesRegex(ValueError, "matching public entrylist link"):
            fetch_kingregistration(EVENT_URL, downloader=lambda *a, **k: (b'<a href="https://example.org/entrylist/example-festival">Entry List</a>', EVENT_URL, "text/html", False))

    def test_pairings_mode_is_not_claimed_for_a_registration_list(self):
        with self.assertRaisesRegex(ValueError, "contain registrations"):
            fetch_kingregistration(EVENT_URL, report_type="pairings", downloader=self.download)

    def test_entry_redirect_cannot_mix_different_events(self):
        def download(url, **kwargs):
            if url == EVENT_URL:
                return EVENT, url, "text/html", False
            return ENTRIES, "https://www.kingregistration.com/entrylist/a-different-event", "text/html", False
        with self.assertRaisesRegex(ValueError, "changed the event identity"):
            fetch_kingregistration(EVENT_URL, downloader=download)

    def test_optional_context_redirect_does_not_import_other_event_facts(self):
        def download(url, **kwargs):
            if url == ENTRY_URL:
                return ENTRIES, url, "text/html", False
            return EVENT, "https://www.kingregistration.com/event/a-different-event", "text/html", False
        result = fetch_kingregistration(ENTRY_URL, downloader=download)
        self.assertEqual(result["tournament"]["feed"]["announcedSetup"], {})
        self.assertEqual(len(result["tournament"]["players"]), 4)

    def test_hidden_or_footer_text_does_not_become_announced_setup(self):
        event = b'''<h2>Example Festival</h2><h2>Unrelated heading</h2>
        <a href="/entrylist/example-festival">Entry List</a>
        <div id="eventdescription"><p>Seven rounds<wbr>. USCF rated Swiss.</p>
        <span hidden>13 rounds; merge for Round 8</span><script>9 rounds</script></div>
        <footer>11 rounds; merge for Round 9</footer>'''
        def download(url, **kwargs):
            return (event if url == EVENT_URL else ENTRIES), url, "text/html", False
        result = fetch_kingregistration(EVENT_URL, downloader=download)["tournament"]
        self.assertEqual(result["name"], "Example Festival")
        self.assertEqual(result["feed"]["announcedSetup"], {"rounds": 7, "profile": "us-chess"})

    def test_sample_registration_csv_retains_availability(self):
        path = Path(__file__).resolve().parents[1] / "data" / "la-state-2026-r1.king.csv"
        result = parse_feed_bytes(path.read_bytes(), path.name, registration=True, provider="kingregistration")
        self.assertEqual(len(result["players"]), 51)
        self.assertEqual(sum(bool(p["rating"]) for p in result["players"]), 48)
        tagorda = next(p for p in result["players"] if p.get("usChessId") == "12840610")
        self.assertEqual(tagorda["scheduledByes"], [{"round": 1, "points": .5}, {"round": 2, "points": .5}, {"round": 3, "points": 0}])
        self.assertEqual(result["completedRounds"], 0)


if __name__ == "__main__":
    unittest.main()
