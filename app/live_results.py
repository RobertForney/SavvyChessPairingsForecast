"""Results-only previews for existing external published encounters."""
from copy import deepcopy

from .feeds import snapshot_hash
from .pairing import audit_history, normalize_rules, COMPLEMENTS, PLAYED_RESULTS
from .pairing_edits import GAME_CODES
from .validation import integer, validate_tournament


def preview_result_edit(tournament, body, rules=None):
    if not isinstance(tournament, dict) or not isinstance(body, dict):
        raise ValueError("Provide the current event and a result update.")
    if isinstance(tournament.get("managed"), dict) and tournament["managed"].get("enabled"):
        raise ValueError("Use Run tournament to enter a managed event's results.")
    if set(body) - {"expectedHash", "round", "results", "reason"}:
        raise ValueError("This editor changes results only; use advanced corrections for assignments.")
    base_hash = snapshot_hash(tournament)
    if body.get("expectedHash") != base_hash:
        raise ValueError("The workspace changed. Reload the published round before saving results.")
    validate_tournament(tournament)
    current, proposed = deepcopy(tournament), deepcopy(tournament)
    rnd = integer(body.get("round"), "Result round", 1, current["rounds"])
    reason = body.get("reason", "Manually entered results")
    if not isinstance(reason, str) or len(reason.strip()) > 500:
        raise ValueError("Describe the result source in at most 500 characters.")
    reason = reason.strip() or "Manually entered results"
    patches = body.get("results")
    if not isinstance(patches, list) or not 1 <= len(patches) <= 100:
        raise ValueError("Select between one and 100 published board results.")
    old = {str(p["id"]): p for p in current["players"]}
    new = {str(p["id"]): p for p in proposed["players"]}
    changes, discarded, used = [], [], set()

    def record(player):
        rows = [r for r in player.get("results", []) if r["round"] == rnd]
        if len(rows) != 1:
            raise ValueError("Each selected player needs exactly one published record in this round.")
        return rows[0]

    def orientation(row):
        actual, assigned = row.get("color"), row.get("assignedColor")
        if actual not in {None, "W", "B"} or assigned not in {None, "W", "B"}:
            raise ValueError("This published board has an invalid color; use advanced corrections.")
        if actual and assigned and actual != assigned:
            raise ValueError("This board's recorded and assigned colors conflict; use advanced corrections.")
        return actual or assigned

    for patch in patches:
        if not isinstance(patch, dict) or set(patch) != {"whiteId", "blackId", "result"}:
            raise ValueError("Each result needs only the published White ID, Black ID and outcome.")
        white, black, code = patch["whiteId"], patch["blackId"], patch["result"]
        if not isinstance(white, str) or not isinstance(black, str) or white == black or white not in old or black not in old:
            raise ValueError("Select two distinct existing players from a published board.")
        if white in used or black in used:
            raise ValueError("A published board or player occurs more than once in this update.")
        used.update((white, black))
        if not isinstance(code, str) or code not in GAME_CODES:
            raise ValueError("Choose a supported board outcome or Unknown / unplayed.")
        wr, br = record(old[white]), record(old[black])
        if str(wr.get("opponentId")) != black or str(br.get("opponentId")) != white:
            raise ValueError("Published opponents changed or are not reciprocal. Reload or use advanced corrections.")
        if orientation(wr) != "W" or orientation(br) != "B":
            raise ValueError("The published White/Black colors are unknown or changed; use advanced corrections.")
        if code == "UNPLAYED" and rnd <= current["completedRounds"]:
            raise ValueError("Use advanced corrections to clear a result from an already completed round.")
        played = code in PLAYED_RESULTS
        wc = "FORFEIT_LOSS" if code == "DOUBLE_FORFEIT" else code
        bc = "FORFEIT_LOSS" if code == "DOUBLE_FORFEIT" else COMPLEMENTS.get(code, "UNPLAYED")
        for identifier, previous, color, result in ((white, wr, "W", wc), (black, br, "B", bc)):
            actual_color = color if played or code == "UNPLAYED" else None
            before = (previous["result"], previous.get("played", previous["result"] in PLAYED_RESULTS), previous.get("color"))
            if (result, played, actual_color) == before:
                continue
            following = record(new[identifier])
            following.update(result=result, played=played, color=actual_color)
            following.pop("points", None)
            if not played and code != "UNPLAYED":
                following["assignedColor"] = color
            change = {"playerId": identifier, "name": old[identifier]["name"],
                      "previous": [deepcopy(previous)], "proposed": deepcopy(following)}
            changes.append(change)
            if previous["result"] != "UNPLAYED":
                discarded.append(deepcopy(change))
    if not changes:
        raise ValueError("No results changed. Select an outcome different from the saved result.")
    warnings = ["Only selected board outcomes change. Other boards, byes, requests and rounds are preserved."]
    if rnd == current["completedRounds"] + 1:
        participants = [p for p in proposed["players"]
                        if p.get("entryRound", 1) <= rnd <= p.get("withdrawnAfterRound", proposed["rounds"])]
        resolved = all(len(rows := [r for r in p.get("results", []) if r["round"] == rnd]) == 1
                       and rows[0]["result"] != "UNPLAYED" for p in participants)
        if participants and resolved:
            probe = deepcopy(proposed)
            probe["completedRounds"] = rnd
            for player in probe["players"]:
                player["results"] = [r for r in player.get("results", []) if r["round"] <= rnd]
            issues, _ = audit_history(probe, normalize_rules(rules))
            issues = [item for item in issues if not item.startswith("All scheduled rounds are complete")]
            if issues:
                warnings.append("These outcomes can be saved, but round completion needs history review: " + " ".join(issues))
            else:
                proposed["completedRounds"] = rnd
                warnings.append(f"Every participant has a final result; round {rnd} is complete.")
        else:
            warnings.append("Unentered results remain unknown; this round is not marked complete.")
    validate_tournament(proposed)
    summary = {"round": rnd, "games": len(patches), "byesOrUnassigned": 0,
        "changedPlayers": len(changes), "changes": changes,
        "discardedOrChangedOutcomes": discarded, "requiresOutcomeReview": bool(discarded),
        "cancelledRequests": [], "previousCompletedRounds": current["completedRounds"],
        "proposedCompletedRounds": proposed["completedRounds"], "reason": reason, "warnings": warnings}
    return {"kind": "manual-pairing-correction", "baseHash": base_hash,
            "tournament": proposed, "summary": summary, "requiresReview": True}
