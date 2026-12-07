"""Manage independent tournament sections from Python without a web workspace."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import director, director_run
from app.chessroster import is_chessroster_url, parse_chessroster
from app.feeds import fetch_feed, parse_feed_bytes
from app.server import pairing_csv

RESULT_FIELDS = ["run_id", "section_key", "event_id", "round", "snapshot_hash", "board", "white_id", "white", "black_id", "black", "result"]


def read_run(path):
    return director_run.validate_run(json.loads(path.read_text(encoding="utf-8-sig")))


def write_json(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def locked_run(path):
    """Fail promptly instead of losing another CLI process's changes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + ".lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise ValueError(f"Another command holds {lock}. If its process has stopped, remove that stale lock before retrying.") from error
    try:
        os.write(descriptor, str(os.getpid()).encode("ascii"))
        os.close(descriptor)
        descriptor = None
        yield
    finally:
        if descriptor is not None:
            os.close(descriptor)
        lock.unlink(missing_ok=True)


def commit(path, run):
    checked = director_run.validate_run(run)
    if path.exists():
        previous = read_run(path)
        backup = path.with_name(path.name + ".backups") / f"revision-{previous['revision']:06}.json"
        if backup.exists():
            if backup.read_bytes() != path.read_bytes():
                raise ValueError("A conflicting revision backup already exists; no run changes were saved.")
        else:
            # Copy exact bytes, including any original formatting.
            backup.parent.mkdir(parents=True, exist_ok=True)
            with backup.open("xb") as stream:
                stream.write(path.read_bytes())
    write_json(path, checked)


def section_record(run, key):
    if key not in run["sections"]:
        raise ValueError(f"Unknown section key {key!r}.")
    return run["sections"][key]


def result_template(key, event, active, run_id):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=RESULT_FIELDS)
    writer.writeheader()
    for board in active["snapshot"]["pairings"]:
        writer.writerow({"run_id": run_id, "section_key": key, "event_id": event["managed"]["eventId"],
            "round": active["number"], "snapshot_hash": active["snapshotHash"], "board": board["board"],
            "white_id": board["white"]["id"], "white": board["white"]["name"],
            "black_id": board["black"]["id"], "black": board["black"]["name"], "result": ""})
    return stream.getvalue()


def read_results(path, key, event, active, run_id):
    expected = {str(b["board"]): b for b in active["snapshot"]["pairings"]}
    results, seen = [], set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not set(RESULT_FIELDS).issubset(reader.fieldnames or []):
            raise ValueError("Use the result template exported from this issued round; its identity columns are required.")
        for row in reader:
            if None in row or any(row.get(field) is None for field in RESULT_FIELDS):
                raise ValueError("Result rows must contain all columns from the exported template.")
            number = row["board"]
            board = expected.get(number)
            valid = (board is not None and number not in seen
                and row["run_id"] == run_id and row["section_key"] == key and row["event_id"] == event["managed"]["eventId"]
                and row["round"] == str(active["number"]) and row["snapshot_hash"] == active["snapshotHash"]
                and row["white_id"] == board["white"]["id"] and row["black_id"] == board["black"]["id"]
                and row["white"] == board["white"]["name"] and row["black"] == board["black"]["name"])
            if not valid:
                raise ValueError("Result file belongs to a different section, event, round or pairing snapshot, or repeats a board.")
            seen.add(number)
            code = row["result"].strip()
            if code == "PENDING":
                results.append({"board": int(number), "result": None})
            elif code:
                if code not in director.RESULT_CODES:
                    raise ValueError("Use W, D, L, FORFEIT_WIN, FORFEIT_LOSS, DOUBLE_FORFEIT or PENDING from White's perspective.")
                results.append({"board": int(number), "result": code})
            # An untouched blank cell preserves a previously saved result.
    if not results:
        raise ValueError("No results entered. Fill result cells, or use PENDING to clear a saved result.")
    return results


def export_section(run, key, output):
    section = section_record(run, key)
    event, rules = section["tournament"], section["rules"]
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "event-backup.json", {"schemaVersion": 1, "kind": "savvy-managed-event", "tournament": event, "rules": rules})
    draft = event["managed"].get("draft")
    active = director.status(event, rules)["activeRound"]
    if draft:
        record = {**draft["forecast"], "status": "draft"}
        (output / f"round-{draft['round']:02}-draft.csv").write_bytes(pairing_csv(record))
    if active:
        record = {**active["snapshot"], **active, "round": active["number"]}
        (output / f"round-{active['number']:02}-issued.csv").write_bytes(pairing_csv(record))
        # Each export gets a new blank template; filled-in sheets are never overwritten.
        template = output / f"round-{active['number']:02}-results-{secrets.token_hex(3)}.csv"
        template.write_text(result_template(key, event, active, run["id"]), encoding="utf-8-sig", newline="")
        print(f"Result template: {template}")
    elif event["managed"]["rounds"]:
        latest = event["managed"]["rounds"][-1]
        record = {**latest["snapshot"], **latest, "round": latest["number"]}
        (output / f"round-{latest['number']:02}-{latest['status']}.csv").write_bytes(pairing_csv(record))


def add_from_args(run, args):
    if args.backup:
        backup = json.loads(args.backup.read_text(encoding="utf-8-sig"))
        event, rules = backup["tournament"], backup["rules"]
    else:
        if args.rounds is None or args.profile is None or args.first_color is None:
            raise ValueError("New sections need explicit --rounds, --profile and --first-color. These are your choices; registration does not confirm them.")
        if args.url:
            incoming = fetch_feed(args.url, section=args.source_section, report_type="registration")
            roster = incoming["tournament"]
            source = {"url": incoming["sourceUrl"]}
        else:
            data = args.registration_file.read_bytes()
            if args.source_url and is_chessroster_url(args.source_url):
                roster = parse_chessroster(data, filename=args.registration_file.name, section=args.source_section,
                                          source_url=args.source_url, report_type="registration")
            else:
                roster = parse_feed_bytes(data, args.registration_file.name, section=args.source_section,
                                          source_url=args.source_url, registration=True)
            source = {"file": str(args.registration_file.resolve()), "url": args.source_url,
                      "sha256": hashlib.sha256(data).hexdigest()}
        setup = {"rounds": args.rounds, "profile": args.profile, "firstRoundColor": args.first_color,
                 "acknowledgeEngineLimits": args.acknowledge_engine_limits}
        event, rules = director_run.registration_event(roster, setup)
        if args.practice:
            event["name"] += " - PRACTICE COPY"
        event["runSource"] = source
        event["warnings"] = list(dict.fromkeys(event.get("warnings", []) + args.assumption))
    return director_run.add_section(run, args.key, event, rules)


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--run", type=Path, required=True, help="Dedicated multi-section run JSON; never the web app's state file")
    commands = result.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--name", required=True)
    add = commands.add_parser("add", help="Add an independent section, even after all previous sections finish")
    add.add_argument("--key", required=True)
    source = add.add_mutually_exclusive_group(required=True)
    source.add_argument("--backup", type=Path)
    source.add_argument("--url")
    source.add_argument("--registration-file", type=Path)
    add.add_argument("--source-section")
    add.add_argument("--source-url", help="Original public URL for a downloaded report")
    add.add_argument("--rounds", type=int)
    add.add_argument("--profile", choices=sorted(director.PROFILES))
    add.add_argument("--first-color", choices=("W", "B"))
    add.add_argument("--acknowledge-engine-limits", action="store_true")
    add.add_argument("--practice", action="store_true")
    add.add_argument("--assumption", action="append", default=[])
    commands.add_parser("status")
    draft = commands.add_parser("draft")
    selection = draft.add_mutually_exclusive_group(required=True)
    selection.add_argument("--key")
    selection.add_argument("--all", action="store_true", help="Draft eligible sections without replacing existing drafts")
    issue = commands.add_parser("issue")
    issue.add_argument("--key", required=True)
    issue.add_argument("--draft-id", required=True, help="ID of the exact reviewed draft")
    results = commands.add_parser("results")
    results.add_argument("--key", required=True)
    results.add_argument("--file", type=Path, required=True)
    close = commands.add_parser("close")
    close.add_argument("--key", required=True)
    close.add_argument("--round", type=int, required=True)
    export = commands.add_parser("export")
    export.add_argument("--key", required=True)
    export.add_argument("--output", type=Path, required=True)
    return result


def main(argv=None):
    # URL-safe draft IDs may begin with '-'. Bind this opaque value explicitly
    # before argparse can mistake it for another option.
    arguments = list(sys.argv[1:] if argv is None else argv)
    for index, argument in enumerate(arguments[:-1]):
        if argument == "--draft-id":
            arguments[index:index + 2] = ["--draft-id=" + arguments[index + 1]]
            break
    args = parser().parse_args(arguments)
    path = args.run.resolve()
    if args.command in {"status", "export"}:
        run = read_run(path)
        if args.command == "export":
            export_section(run, args.key, args.output.resolve())
    else:
        with locked_run(path):
            if args.command == "init":
                if path.exists():
                    raise ValueError("This run already exists. Add sections or resume it.")
                run = director_run.create_run(args.name)
            else:
                run = read_run(path)
                if args.command == "add":
                    run = add_from_args(run, args)
                elif args.command == "draft":
                    keys = [args.key] if args.key else [key for key, s in run["sections"].items()
                        if director.status(s["tournament"], s["rules"])["canGenerate"] and not s["tournament"]["managed"].get("draft")]
                    if not keys:
                        raise ValueError("No eligible undrafted sections. Existing drafts and finished sections were preserved.")
                    # All targets are staged in memory; failure commits none of them.
                    for key in keys:
                        run = director_run.operate_section(run, key, "draft")
                        selected = section_record(run, key)["tournament"]["managed"]["draft"]
                        if not selected["quality"]["canIssue"]:
                            raise ValueError(f"Section {key}: " + " ".join(selected["quality"]["issues"]))
                elif args.command == "issue":
                    run = director_run.operate_section(run, args.key, "issue", draft_id=args.draft_id)
                elif args.command in {"results", "close"}:
                    section = section_record(run, args.key)
                    event, rules = section["tournament"], section["rules"]
                    active = director.status(event, rules)["activeRound"]
                    if not active:
                        raise ValueError("This section has no issued round in progress.")
                    if args.command == "results":
                        entries = read_results(args.file, args.key, event, active, run["id"])
                        run = director_run.operate_section(run, args.key, "results", results=entries)
                    else:
                        if active["number"] != args.round:
                            raise ValueError("The selected round is not this section's active round.")
                        run = director_run.operate_section(run, args.key, "close")
            commit(path, run)
    print(json.dumps(director_run.run_status(run), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError) as error:
        print(f"Tournament command stopped: {error}", file=sys.stderr)
        sys.exit(1)
