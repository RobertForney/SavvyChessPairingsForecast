"""Exercise persisted independent sections through the Python director CLI."""
from contextlib import redirect_stdout
from copy import deepcopy
import csv
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import director

ROOT = Path(__file__).resolve().parents[1]


def managed_fixture(*, rounds=2, acknowledged=True, complete=False):
    event, rules = director.create_event({"name": "Independent club section", "rounds": rounds,
        "profile": "us-chess", "firstRoundColor": "W", "acknowledgeEngineLimits": acknowledged})
    for name, rating in (("Ada", 1900), ("Ben", 1800), ("Cara", 1700), ("Dev", 1600)):
        event = director.upsert_player(event, {"name": name, "rating": rating})
    if complete:
        for number in range(1, rounds + 1):
            event = director.generate_draft(event, rules)
            event = director.issue_round(event, rules, event["managed"]["draft"]["id"])
            active = director.status(event, rules)["activeRound"]
            event = director.record_results(event, number, [{"board": board["board"], "result": "D"}
                for board in active["snapshot"]["pairings"]])
            event = director.close_round(event, rules, number)
    return event, rules


def load_cli(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/director_run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DirectorRunCLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cli = load_cli("tested_director_run_cli")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.path = self.base / "run.json"
        self.call("init", "--name", "Club tournament")

    def call(self, *arguments):
        with redirect_stdout(io.StringIO()):
            return self.cli.main(["--run", str(self.path), *map(str, arguments)])

    def read(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def add(self, key, **fixture_options):
        event, rules = managed_fixture(**fixture_options)
        backup = self.base / f"{key}-backup.json"
        backup.write_text(json.dumps({"tournament": event, "rules": rules}), encoding="utf-8")
        self.call("add", "--key", key, "--backup", backup)
        return self.read()["sections"][key]

    def issue(self, key):
        event = self.read()["sections"][key]["tournament"]
        if not event["managed"].get("draft"):
            self.call("draft", "--key", key)
        draft = self.read()["sections"][key]["tournament"]["managed"]["draft"]
        self.call("issue", "--key", key, "--draft-id", draft["id"])
        return self.read()["sections"][key]["tournament"]

    def template(self, key, label="sheet"):
        output = self.base / label
        before = self.path.read_bytes()
        self.call("export", "--key", key, "--output", output)
        self.assertEqual(self.path.read_bytes(), before, "Export must not mutate the run")
        paths = list(output.glob("round-*-results-*.csv"))
        self.assertEqual(len(paths), 1)
        with paths[0].open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        return paths[0], rows

    def write_rows(self, path, rows):
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.cli.RESULT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def test_batch_draft_failure_saves_none_of_the_staged_sections(self):
        self.add("open")
        self.add("restricted", acknowledged=False)
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "acknowledge"):
            self.call("draft", "--all")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(all(not section["tournament"]["managed"]["draft"] for section in self.read()["sections"].values()))
        self.assertFalse(self.path.with_name(self.path.name + ".lock").exists())

    def test_draft_all_preserves_existing_reviewed_draft(self):
        self.add("open")
        self.call("draft", "--key", "open")
        reviewed = deepcopy(self.read()["sections"]["open"])
        self.add("u1300")
        self.call("draft", "--all")
        saved = self.read()
        self.assertEqual(saved["sections"]["open"], reviewed)
        self.assertIsNotNone(saved["sections"]["u1300"]["tournament"]["managed"]["draft"])
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.call("draft", "--all")
        self.assertEqual(self.path.read_bytes(), before)

    def test_add_after_completion_keeps_completed_section(self):
        completed = self.add("open", rounds=1, complete=True)
        self.assertEqual(completed["tournament"]["completedRounds"], 1)
        self.add("u1300")
        self.assertEqual(self.read()["sections"]["open"], completed)
        self.call("draft", "--all")
        saved = self.read()
        self.assertEqual(saved["sections"]["open"], completed)
        self.assertEqual(saved["sections"]["u1300"]["tournament"]["managed"]["draft"]["round"], 1)

    def test_one_section_advances_while_other_issued_section_is_unchanged(self):
        self.add("open")
        self.add("u1300")
        self.call("draft", "--all")
        self.issue("open")
        self.issue("u1300")
        other = deepcopy(self.read()["sections"]["open"])
        path, rows = self.template("u1300")
        for row in rows:
            row["result"] = "D"
        self.write_rows(path, rows)
        self.call("results", "--key", "u1300", "--file", path)
        self.call("close", "--key", "u1300", "--round", "1")
        self.call("draft", "--key", "u1300")
        saved = self.read()
        self.assertEqual(saved["sections"]["open"], other)
        self.assertEqual(saved["sections"]["u1300"]["tournament"]["completedRounds"], 1)
        self.assertEqual(saved["sections"]["u1300"]["tournament"]["managed"]["draft"]["round"], 2)

    def test_duplicate_add_leaves_persisted_bytes_unchanged(self):
        self.add("open")
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.call("add", "--key", "open", "--backup", self.base / "open-backup.json")
        self.assertEqual(self.path.read_bytes(), before)

    def test_reviewed_draft_id_beginning_with_hyphen_can_be_issued(self):
        self.add("open")
        with patch("app.director.secrets.token_urlsafe", return_value="-" + "x" * 23):
            self.call("draft", "--key", "open")
        draft_id = self.read()["sections"]["open"]["tournament"]["managed"]["draft"]["id"]
        self.call("issue", "--key", "open", "--draft-id", draft_id)
        self.assertEqual(self.read()["sections"]["open"]["tournament"]["managed"]["rounds"][0]["status"], "issued")

    def test_wrong_section_results_rejected_with_same_board_and_player_ids(self):
        self.add("open")
        self.add("u1300")
        first, second = self.issue("open"), self.issue("u1300")
        a = first["managed"]["rounds"][-1]["snapshot"]["pairings"][0]
        b = second["managed"]["rounds"][-1]["snapshot"]["pairings"][0]
        self.assertEqual((a["board"], a["white"]["id"], a["black"]["id"]), (b["board"], b["white"]["id"], b["black"]["id"]))
        path, rows = self.template("open")
        rows[0]["result"] = "W"
        self.write_rows(path, rows)
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.call("results", "--key", "u1300", "--file", path)
        self.assertEqual(self.path.read_bytes(), before)

    def test_result_identity_columns_reject_stale_and_wrong_bindings(self):
        self.add("open")
        self.issue("open")
        path, original = self.template("open")
        for field, invalid in (("run_id", "another-run"), ("section_key", "u1300"), ("event_id", "old-event"),
                               ("round", "2"), ("snapshot_hash", "0" * 64), ("white_id", "p999"), ("black_id", "p999")):
            with self.subTest(field=field):
                self.assertIn(field, original[0])
                rows = deepcopy(original)
                rows[0]["result"], rows[0][field] = "W", invalid
                self.write_rows(path, rows)
                before = self.path.read_bytes()
                with self.assertRaises(ValueError):
                    self.call("results", "--key", "open", "--file", path)
                self.assertEqual(self.path.read_bytes(), before)

    def test_blank_preserves_saved_results_and_pending_explicitly_clears(self):
        self.add("open")
        self.issue("open")
        path, rows = self.template("open")
        self.assertEqual(len(rows), 2)
        rows[0]["result"] = "W"
        self.write_rows(path, rows)
        self.call("results", "--key", "open", "--file", path)
        rows[0]["result"], rows[1]["result"] = "", "D"
        self.write_rows(path, rows)
        self.call("results", "--key", "open", "--file", path)
        active = self.read()["sections"]["open"]["tournament"]["managed"]["rounds"][-1]
        self.assertEqual(active["results"], {rows[0]["board"]: "W", rows[1]["board"]: "D"})
        rows[0]["result"], rows[1]["result"] = "PENDING", ""
        self.write_rows(path, rows)
        self.call("results", "--key", "open", "--file", path)
        active = self.read()["sections"]["open"]["tournament"]["managed"]["rounds"][-1]
        self.assertEqual(active["results"], {rows[1]["board"]: "D"})
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "Every board"):
            self.call("close", "--key", "open", "--round", "1")
        self.assertEqual(self.path.read_bytes(), before)

    def test_existing_lock_rejects_write_and_preserves_foreign_lock(self):
        self.add("open")
        lock = self.path.with_name(self.path.name + ".lock")
        lock.write_text("another process", encoding="ascii")
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "Another command holds"):
            self.call("draft", "--key", "open")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(lock.read_text(encoding="ascii"), "another process")

    def test_restart_preserves_event_draft_and_snapshot_ids(self):
        self.add("open")
        self.add("u1300")
        self.call("draft", "--all")
        self.issue("open")
        before, before_bytes = deepcopy(self.read()), self.path.read_bytes()
        restarted = load_cli("restarted_director_run_cli")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(restarted.main(["--run", str(self.path), "status"]), 0)
        self.assertEqual(self.path.read_bytes(), before_bytes)
        reloaded = restarted.read_run(self.path)
        for key in ("open", "u1300"):
            self.assertEqual(reloaded["sections"][key], before["sections"][key])


if __name__ == "__main__":
    unittest.main()
