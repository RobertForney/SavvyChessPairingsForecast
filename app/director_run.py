"""Independent managed sections grouped in a Python-first tournament run."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import re
import secrets

from . import director
from .validation import integer, validate_tournament

KIND = "savvy-director-run"
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _key(value):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError("Section keys need 1-80 letters, numbers, underscores, dots or hyphens, starting with a letter or number.")
    return value


def _audit(run, action, key=None):
    run["revision"] += 1
    run["audit"].append({"revision": run["revision"], "at": _now(), "action": action, "sectionKey": key})


def create_run(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Enter a run name.")
    run = {"kind": KIND, "schemaVersion": 1, "id": secrets.token_urlsafe(18),
           "name": name.strip()[:240], "createdAt": _now(), "revision": 0, "sections": {}, "audit": []}
    _audit(run, "run-created")
    return validate_run(run)


def validate_run(raw):
    if not isinstance(raw, dict) or raw.get("kind") != KIND or type(raw.get("schemaVersion")) is not int or raw["schemaVersion"] != 1:
        raise ValueError("Provide a supported multi-section director run.")
    result = deepcopy(raw)
    for field in ("id", "name", "createdAt"):
        if not isinstance(raw.get(field), str) or not raw[field].strip():
            raise ValueError(f"Run {field} is missing or invalid.")
    result["revision"] = integer(raw.get("revision"), "Run revision", 1, 10000000)
    sections = raw.get("sections")
    if not isinstance(sections, dict) or len(sections) > 100:
        raise ValueError("Run sections must be an object containing at most 100 sections.")
    result["sections"], event_ids = {}, set()
    for key, section in sections.items():
        _key(key)
        if not isinstance(section, dict) or not isinstance(section.get("rules"), dict):
            raise ValueError(f"Section {key} needs a managed tournament and rules.")
        event = director.validate_managed(section.get("tournament"))
        rules = director.validate_rules(event, section["rules"])
        event_id = event["managed"]["eventId"]
        if event_id in event_ids:
            raise ValueError("Each section needs a distinct managed event identity.")
        event_ids.add(event_id)
        result["sections"][key] = {**deepcopy(section), "tournament": event, "rules": rules}
    audit = raw.get("audit")
    if not isinstance(audit, list) or len(audit) != result["revision"]:
        raise ValueError("Run audit must describe every revision.")
    for revision, entry in enumerate(audit, 1):
        if (not isinstance(entry, dict) or type(entry.get("revision")) is not int or entry["revision"] != revision
                or not isinstance(entry.get("action"), str) or not isinstance(entry.get("at"), str)):
            raise ValueError("Run audit revisions are malformed.")
    return result


def add_section(run, key, tournament, rules):
    result = validate_run(run)
    _key(key)
    if key in result["sections"]:
        raise ValueError(f"Section key {key!r} already exists; existing sections cannot be replaced.")
    event = director.validate_managed(tournament)
    normalized = director.validate_rules(event, rules)
    if any(s["tournament"]["managed"]["eventId"] == event["managed"]["eventId"] for s in result["sections"].values()):
        raise ValueError("This managed event identity is already in the run.")
    result["sections"][key] = {"tournament": event, "rules": normalized}
    _audit(result, "section-added", key)
    return validate_run(result)


def operate_section(run, key, action, *, results=None, draft_id=None, reason=None, expected_revision=None):
    event_run = validate_run(run)
    if expected_revision is not None:
        expected_revision = integer(expected_revision, "Expected run revision", 1, 10000000)
        if expected_revision != event_run["revision"]:
            raise ValueError("The run changed; reload before applying this operation.")
    if key not in event_run["sections"]:
        raise ValueError(f"Unknown section key {key!r}.")
    section = event_run["sections"][key]
    event, rules = section["tournament"], section["rules"]
    if action == "draft":
        updated = director.generate_draft(event, rules)
    elif action == "issue":
        updated = director.issue_round(event, rules, draft_id)
    elif action == "results":
        active = director.status(event, rules)["activeRound"]
        if not active:
            raise ValueError("This section has no issued round in progress.")
        updated = director.record_results(event, active["number"], results, expected_revision=event["managed"]["revision"])
    elif action == "close":
        active = director.status(event, rules)["activeRound"]
        if not active:
            raise ValueError("This section has no issued round in progress.")
        updated = director.close_round(event, rules, active["number"])
    elif action == "discard":
        updated = director.discard_draft(event)
    elif action == "reopen":
        updated = director.reopen_latest(event, rules, reason)
    else:
        raise ValueError("Use draft, issue, results, close, discard or reopen for one section.")
    section["tournament"] = updated
    _audit(event_run, "section-" + action, key)
    return validate_run(event_run)


def run_status(run):
    checked = validate_run(run)
    summaries = {}
    for key, section in checked["sections"].items():
        event, rules = section["tournament"], section["rules"]
        status = director.status(event, rules)
        draft, active = status["draft"], status["activeRound"]
        outcome = draft["forecast"] if draft else active["snapshot"] if active else {}
        summaries[key] = {"name": event["name"], "section": event["section"], "eventId": event["managed"]["eventId"],
            "revision": event["managed"]["revision"], "stage": status["stage"], "players": len(event["players"]),
            "rounds": event["rounds"], "completedRounds": event["completedRounds"],
            "nextRound": None if status["stage"] == "complete" else event["completedRounds"] + 1,
            "canGenerate": status["canGenerate"], "canIssue": status["canIssue"], "canClose": status["canClose"],
            "draftId": draft["id"] if draft else None, "draftRound": draft["round"] if draft else None,
            "activeRound": active["number"] if active else None, "unresolvedBoards": status["unresolvedBoards"],
            "games": len(outcome.get("pairings", [])), "requestedByes": len(outcome.get("requestedByes", [])),
            "allocatedByes": len(outcome.get("byes", [])), "profile": rules["profile"],
            "engine": outcome.get("engine"), "issues": status["issues"], "warnings": status["warnings"]}
    stage = "empty" if not summaries else "complete" if all(s["stage"] == "complete" for s in summaries.values()) else "active"
    return {"id": checked["id"], "name": checked["name"], "revision": checked["revision"], "stage": stage, "sections": summaries}


def registration_event(roster, setup):
    if not isinstance(roster, dict) or not isinstance(setup, dict):
        raise ValueError("Provide a registration roster and explicit managed setup.")
    if any(field not in setup for field in ("rounds", "profile", "firstRoundColor")):
        raise ValueError("Choose rounds, profile and firstRoundColor explicitly.")
    if roster.get("completedRounds", 0) or roster.get("latestRound", 0):
        raise ValueError("Use registration-only input, without completed rounds or game history.")
    players = roster.get("players")
    if not isinstance(players, list) or not players:
        raise ValueError("The registration roster needs players.")
    for player in players:
        if not isinstance(player, dict) or player.get("results"):
            raise ValueError("Registration-only input cannot contain game history.")
        if any(field in player for field in ("initialScore", "reportedScore", "sourceReportedScore", "score")):
            raise ValueError("Registration-only input cannot contain standings points.")
    clean = validate_tournament({**roster, "rounds": setup["rounds"]})
    settings = clean.get("sourceSettings", {})
    schedules = {p.get("schedule") for p in clean["players"] if p.get("schedule")}
    if len(schedules) > 1 or settings.get("schedulePolicy") in {"separate", "merge"} or settings.get("mergeRound"):
        raise ValueError("Add each independent section separately; combined schedules need their own reviewed pool policy.")
    event, rules = director.create_event({"name": clean["name"], "section": clean["section"], **deepcopy(setup)})
    fields = {"name", "rating", "pairingRating", "usChessId", "fideId", "scheduledByes", "team",
              "active", "entryRound", "withdrawnAfterRound", "pairingNumber"}
    identities = []
    for player in clean["players"]:
        event = director.upsert_player(event, {k: deepcopy(v) for k, v in player.items() if k in fields})
        identities.append({"sourceId": player["id"], "localId": event["players"][-1]["id"], "name": player["name"]})
    event["registrationSource"] = {"provenance": deepcopy(clean.get("provenance", {})), "feed": deepcopy(clean.get("feed", {})),
        "sourceSettings": deepcopy(settings), "identityMap": identities, "settingsConfirmed": False}
    event["warnings"] = list(dict.fromkeys(clean.get("warnings", []) + setup.get("warnings", []) + [
        "Local setup choices are unconfirmed by registration: round count, procedure, initial color, starting order and acceleration require review."]))
    return director.validate_managed(event), rules
