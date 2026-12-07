"""Forecast the round after published pending games without committing outcomes."""
from copy import deepcopy

from .pairing import audit_history, normalize_rules
from .validation import integer, validate_tournament


def round_summary(tournament):
    """Published assignments and reviewed completion are separate boundaries."""
    total = integer(tournament.get("rounds", 50), "Tournament rounds", 1, 50)
    completed = integer(tournament.get("completedRounds", 0), "Completed rounds", 0, total)
    recorded = [integer(record["round"], "Published record round", 1, total)
                for player in tournament.get("players", []) for record in player.get("results", [])]
    latest = max([completed, *recorded])
    final_published, complete = latest >= total, completed >= total
    return {"completedRounds": completed, "latestPublishedRound": latest,
            "targetRound": None if final_published or complete else max(completed, latest) + 1,
            "finalRoundPublished": final_published, "sectionComplete": complete}


def recommended_target_round(tournament):
    return round_summary(tournament)["targetRound"]


def analyze_projection(tournament, rules, base_forecast=None, *, target_round=None, settings=None):
    """Use a temporary analysis horizon; saved completion and results stay real."""
    from .confidence import analyze_confidence, _apply_event_choices

    if tournament.get("managed", {}).get("enabled"):
        raise ValueError("Use a Follow tournament workspace to analyze published pairings.")
    actual = validate_tournament(tournament)
    completed = actual["completedRounds"]
    summary = round_summary(actual)
    target = recommended_target_round(actual) if target_round is None else integer(target_round, "Forecast round", 1, actual["rounds"])
    if target is None:
        raise ValueError("All scheduled rounds are complete; there is no future round to forecast." if summary["sectionComplete"]
                         else "The final round's pairings are published. Finish reviewing those results; there is no later round to forecast.")
    if target > actual["rounds"]:
        raise ValueError("All scheduled rounds are complete; there is no future round to forecast.")
    if not completed < target <= max(completed, summary["latestPublishedRound"]) + 1:
        raise ValueError("Forecast the next round or a round supported by the published assignments; missing intervening history must be reviewed.")
    horizon = target - 1
    scenario_input = deepcopy(actual)
    scenario_input["completedRounds"] = horizon
    scenario_input.pop("_projectionParticipation", None)
    unknown_participation = []
    if horizon > completed:
        missing = [p for p in scenario_input["players"]
                   if p.get("entryRound", 1) <= horizon <= p.get("withdrawnAfterRound", actual["rounds"])
                   and not any(r["round"] == horizon for r in p["results"])]
        if len(missing) > 1:
            raise ValueError("More than one player lacks a published assignment. Review their opponents or participation before projecting another round.")
        if missing:
            player = missing[0]
            unknown_participation = [{"playerId": player["id"], "name": player["name"], "round": horizon,
                "choices": ["withdrawn", "zero", "half", "full"],
                "note": "Conditional absence/bye assumptions; missing opponents and new entrant scenarios are not inferred."}]
            scenario_input["_projectionParticipation"] = deepcopy(unknown_participation)
    for player in scenario_input["players"]:
        player["results"] = [record for record in player["results"] if record["round"] <= horizon]
        # Totals explicitly scoped to later source rounds cannot inform this cutoff.
        source_round = player.get("sourceReportedRound", 0)
        if source_round > horizon or horizon > completed and source_round == horizon:
            player.pop("sourceReportedScore", None)
            player.pop("sourceReportedRound", None)
            player.pop("reportedScore", None)
    if horizon > completed:
        # Validate known participation/opponents/colors without treating a
        # hypothetical outcome as evidence. This copy is discarded immediately.
        probe = deepcopy(scenario_input)
        for item in unknown_participation:
            _apply_event_choices(probe, {f"participation:{item['round']}:{item['playerId']}": "withdrawn"})
        for player in probe["players"]:
            for record in player["results"]:
                if record["result"] == "UNPLAYED":
                    if not record.get("opponentId") or record.get("color") not in {"W", "B"}:
                        raise ValueError("Import every published opponent and assigned color before forecasting beyond an unfinished round.")
                    record.update(result="D", played=True)
                    record.pop("points", None)
        issues, _ = audit_history(probe, normalize_rules(rules))
        if issues:
            raise ValueError("Published history needs review before this projection: " + " ".join(issues))
    result = analyze_confidence(scenario_input, rules, base_forecast, settings=settings)
    result["projection"] = {"actualCompletedRounds": completed, "analysisThroughRound": horizon,
                            "targetRound": target, "provisional": horizon > completed}
    if unknown_participation:
        result["projection"]["unknownParticipation"] = unknown_participation
        result["assumptions"] = ["One player has no published assignment. Scenarios condition on withdrawal before that round, or an unplayed zero/half/full-point award followed by returning next round. These are hypotheses, not saved facts; unknown played encounters are not modelled.", *result.get("assumptions", [])]
    if horizon > completed:
        result["assumptions"] = [f"Only {completed} rounds are recorded complete. Round {target} is projected from published round {horizon} assignments; unresolved outcomes are hypotheses and are not saved.", *result.get("assumptions", [])]
    return result
