"""Explicit, reciprocal corrections to an external event's published round.

Assignments are evidence, separate from the restrictions used to forecast the
next round. A changed encounter never inherits the previous encounter's result.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone

from .feeds import snapshot_hash
from .pairing import COMPLEMENTS, PLAYED_RESULTS, POINTS
from .validation import integer, number, validate_tournament

GAME_CODES = set(COMPLEMENTS) | {"UNPLAYED", "DOUBLE_FORFEIT"}
BYE_CODES = {"BYE", "HBYE", "ZERO", "UNPLAYED"}


def _unmanaged(tournament):
    if tournament.get("managed", {}).get("enabled"):
        raise ValueError("Use Run tournament's correction controls for a managed event.")


def _record(round_, opponent, color, code, played=None):
    return {"round": round_, "opponentId": opponent, "color": color,
            "result": code, "played": code in PLAYED_RESULTS if played is None else played}


def _meaning(record):
    if record is None:
        return None
    return {key: record.get(key, POINTS.get(record.get("result"), 0) if key == "points"
                            else record.get("result") in PLAYED_RESULTS if key == "played" else None)
            for key in ("opponentId", "color", "result", "played", "points")}


def preview_pairing_edit(tournament, body):
    """Replace one round in a preview, retaining all other rounds and settings.

    ``boards`` use whiteId/blackId and a result from White's perspective. A new
    encounter must use UNPLAYED unless confirmedResult=true explicitly declares
    that its supplied outcome was checked against the new pairing. ``byes`` use
    playerId/result and optional points for a pairing-allocated BYE. Omitted
    players lose only this round's record, visibly listed in the preview.
    """
    _unmanaged(tournament)
    if not isinstance(body, dict):
        raise ValueError("Provide a round correction object.")
    current = validate_tournament(tournament)
    round_ = integer(body.get("round"), "Correction round", 1, current["rounds"])
    reason = str(body.get("reason") or "").strip()
    if not reason or len(reason) > 500:
        raise ValueError("Describe the published correction in 1 to 500 characters.")
    boards, byes = body.get("boards", []), body.get("byes", [])
    if not isinstance(boards, list) or not isinstance(byes, list) or len(boards) + len(byes) > 1000:
        raise ValueError("Provide at most 1,000 board and bye rows.")
    by_id = {p["id"]: p for p in current["players"]}
    old = {p["id"]: [r for r in p.get("results", []) if r["round"] == round_] for p in current["players"]}
    replacement, assignments = {}, []

    def claim(identifier):
        if not isinstance(identifier, str) or identifier not in by_id:
            raise ValueError("Every assignment must select a player in this tournament.")
        if identifier in replacement:
            raise ValueError(f"{by_id[identifier]['name']} appears more than once in round {round_}.")
        replacement[identifier] = None
        return identifier

    for board in boards:
        if not isinstance(board, dict):
            raise ValueError("Each board must be an object.")
        white, black = claim(board.get("whiteId")), claim(board.get("blackId"))
        code = board.get("result", "UNPLAYED")
        if code not in GAME_CODES:
            raise ValueError("Choose a supported game outcome or Unknown / unplayed.")
        if "confirmedResult" in board and not isinstance(board["confirmedResult"], bool):
            raise ValueError("Result confirmation must be true or false.")
        same_encounter = (len(old[white]) == len(old[black]) == 1
                          and old[white][0].get("opponentId") == black
                          and old[black][0].get("opponentId") == white)
        if not same_encounter and code != "UNPLAYED" and board.get("confirmedResult") is not True:
            raise ValueError("A changed opponent cannot inherit a result. Choose Unknown / unplayed or explicitly verify the new result.")
        played = board.get("played", code in PLAYED_RESULTS)
        if not isinstance(played, bool) or played and code not in PLAYED_RESULTS:
            raise ValueError("Only a played game outcome can count toward played color history.")
        # Pending assignments retain their assigned colors, but not played history.
        colors = ("W", "B") if played or code == "UNPLAYED" else (None, None)
        wc = "FORFEIT_LOSS" if code == "DOUBLE_FORFEIT" else code
        bc = "FORFEIT_LOSS" if code == "DOUBLE_FORFEIT" else COMPLEMENTS.get(code, "UNPLAYED")
        for identifier, opponent, color, result in ((white, black, colors[0], wc), (black, white, colors[1], bc)):
            record = _record(round_, opponent, color, result, played)
            if len(old[identifier]) == 1 and _meaning(old[identifier][0]) == _meaning(record):
                record = deepcopy(old[identifier][0])
            replacement[identifier] = record
        assignments.append({"whiteId": white, "blackId": black, "result": code, "played": played})

    for bye in byes:
        if not isinstance(bye, dict):
            raise ValueError("Each bye or unassigned row must be an object.")
        identifier = claim(bye.get("playerId"))
        code = bye.get("result", "UNPLAYED")
        if code not in BYE_CODES:
            raise ValueError("Use a full, half, zero-point bye or an unassigned unknown result.")
        record = _record(round_, None, None, code, False)
        if code == "BYE" and "points" in bye:
            record["points"] = number(bye["points"], "Bye points", 0, 1)
        if len(old[identifier]) == 1 and _meaning(old[identifier][0]) == _meaning(record):
            record = deepcopy(old[identifier][0])
        replacement[identifier] = record

    proposed = deepcopy(current)
    changes, removed_outcomes, cancelled_requests = [], [], []
    for player in proposed["players"]:
        identifier = player["id"]
        previous, following = old[identifier], replacement.get(identifier)
        # Explicit manual assignment review can supersede an announced bye.
        # Only this round's contradictory request is cancelled; normal feed
        # refreshes never perform this cancellation automatically.
        requests = player.get("scheduledByes", [])
        for request in requests:
            if request["round"] != round_ or following is None:
                continue
            code = following["result"]
            explicit = following.get("opponentId") is not None or code in {"BYE", "HBYE", "ZERO"}
            actual_points = following.get("points", POINTS.get(code, 0))
            matches_request = following.get("opponentId") is None and code in {"BYE", "HBYE", "ZERO"} and actual_points == request["points"]
            if explicit and not matches_request:
                cancelled_requests.append({"playerId": identifier, "name": player["name"], "round": round_,
                                           "previousRequest": deepcopy(request), "actualAssignment": deepcopy(following)})
        if any(c["playerId"] == identifier for c in cancelled_requests):
            player["scheduledByes"] = [r for r in requests if r["round"] != round_]
        if len(previous) == (1 if following else 0) and (not previous or _meaning(previous[0]) == _meaning(following)):
            continue
        if previous or following:
            change = {"playerId": identifier, "name": player["name"], "previous": deepcopy(previous), "proposed": deepcopy(following)}
            changes.append(change)
            # Any result belonging to an abandoned encounter must be reviewed,
            # including when a separately verified new result is supplied.
            if any(r.get("result") != "UNPLAYED" and (following is None
                   or r.get("opponentId") != following.get("opponentId")
                   or r.get("result") != following.get("result")) for r in previous):
                removed_outcomes.append(change)
        player["results"] = [r for r in player.get("results", []) if r["round"] != round_]
        if following:
            player["results"].append(deepcopy(following))
            player["results"].sort(key=lambda r: r["round"])

    advance = body.get("advanceCompletedRound", False)
    if not isinstance(advance, bool):
        raise ValueError("Round completion must be true or false.")
    if advance:
        if round_ != current["completedRounds"] + 1:
            raise ValueError("Only the next recorded round can be marked complete.")
        for player in proposed["players"]:
            if player.get("entryRound", 1) <= round_ <= player.get("withdrawnAfterRound", proposed["rounds"]):
                records = [r for r in player.get("results", []) if r["round"] == round_]
                if len(records) != 1 or records[0]["result"] == "UNPLAYED":
                    raise ValueError("Every participating player needs a reviewed final outcome before marking the round complete.")
        proposed["completedRounds"] = round_
    proposed = validate_tournament(proposed)
    summary = {"round": round_, "games": len(boards), "byesOrUnassigned": len(byes),
               "changedPlayers": len(changes), "changes": changes, "discardedOrChangedOutcomes": removed_outcomes,
               "requiresOutcomeReview": bool(removed_outcomes or cancelled_requests), "cancelledRequests": cancelled_requests, "previousCompletedRounds": current["completedRounds"],
               "proposedCompletedRounds": proposed["completedRounds"], "reason": reason,
               "warnings": ["A changed encounter has no result unless its new outcome was explicitly verified. Other rounds and forecast restrictions are preserved. Contradictory bye requests in this round are explicitly listed for cancellation."]}
    if any(r.get("result") == "UNPLAYED" for r in replacement.values()) or any(old[p] and p not in replacement for p in old):
        summary["warnings"].append("This round has unknown or removed history. A next-round forecast must wait for the missing outcomes or a separate uncertainty analysis.")
    return {"kind": "manual-pairing-correction", "baseHash": snapshot_hash(tournament),
            "tournament": proposed, "summary": summary, "requiresReview": True}


def apply_pairing_edit(current, preview, confirm_outcome_review=False):
    """Apply a server-held preview after checking its workspace and review flag."""
    _unmanaged(current)
    if not isinstance(preview, dict) or preview.get("kind") != "manual-pairing-correction":
        raise ValueError("Prepare a manual pairing correction preview first.")
    if preview.get("baseHash") != snapshot_hash(current):
        raise ValueError("The workspace changed after this correction was prepared. Review it again.")
    if preview["summary"]["requiresOutcomeReview"] and confirm_outcome_review is not True:
        raise ValueError("Review and acknowledge the affected previous outcomes and bye requests before applying this correction.")
    proposed = deepcopy(preview["tournament"])
    provenance = proposed.setdefault("provenance", {})
    history = provenance.setdefault("pairingCorrections", [])
    if not isinstance(history, list):
        raise ValueError("Existing pairing correction provenance must be a list.")
    history.append({"at": datetime.now(timezone.utc).isoformat(), "baseHash": preview["baseHash"],
                    "round": preview["summary"]["round"], "reason": preview["summary"]["reason"],
                    "changes": deepcopy(preview["summary"]["changes"]),
                    "cancelledRequests": deepcopy(preview["summary"].get("cancelledRequests", []))})
    provenance["pairingCorrections"] = history[-200:]
    return validate_tournament(proposed)
