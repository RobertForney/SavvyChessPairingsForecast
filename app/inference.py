"""Fit supported rule hypotheses to historical assignment evidence without lookahead."""
from __future__ import annotations
from collections import defaultdict
from copy import deepcopy
from fractions import Fraction
from itertools import product
import hashlib
import json
import time

from .execution import execution_budget, deadline
from .pairing import POINTS, forecast, normalize_rules
from .validation import integer, validate_tournament

PROFILES = {"us-chess", "fide-dutch"}
METRIC_KEYS = ("opponentMatched", "opponentComparable", "colorMatched", "colorComparable", "byeMatched", "byeComparable")
PLAYER_SETUP = ("id", "name", "rating", "pairingRating", "pairingNumber", "seed", "team", "schedule", "schedulePairingNumber", "initialScore", "hasPriorRatedGames")
SETUP_KEYS = ("name", "section", "rounds", "scoring", "pairingSystem")
SOURCE_SETUP = ("pairingSystem", "win", "draw", "loss", "mergeRound", "schedulePolicy")


def _metrics():
    return {key: 0 for key in METRIC_KEYS}


def _options(raw):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Inference settings must be an object.")
    result = dict(raw)
    for key, default, low, high in (("maxRounds", 3, 1, 5), ("maxHypotheses", 24, 1, 24), ("budgetMillis", 8000, 100, 8000)):
        result[key] = integer(raw.get(key, default), key, low, high)
    if not isinstance(result.get("ruleKnowledge", {}), dict) or any(value not in {"known", "assumed"} for value in result.get("ruleKnowledge", {}).values()):
        raise ValueError("Rule knowledge must mark settings known or assumed.")
    result.setdefault("ruleKnowledge", {})
    if not isinstance(result.get("eventKnowledge", {}), dict) or any(value not in {"known", "assumed"} for value in result.get("eventKnowledge", {}).values()):
        raise ValueError("Event knowledge must mark settings known or assumed.")
    result.setdefault("eventKnowledge", {})
    if "profiles" in result and (not isinstance(result["profiles"], list) or not result["profiles"] or any(p not in PROFILES for p in result["profiles"])):
        raise ValueError("Inference profiles must be US Chess or FIDE Dutch.")
    return result


def _hypotheses(source, rules, settings):
    tracking, known = source.get("tracking", {}), settings["ruleKnowledge"]
    if settings.get("profiles"):
        profiles = list(dict.fromkeys(settings["profiles"]))
    elif tracking.get("enabled") and tracking.get("profile", "unknown") == "unknown" and known.get("profile") != "known":
        profiles = [rules["profile"]] + sorted(PROFILES - {rules["profile"]})
    else:
        profiles = [rules["profile"]]
    profiles = [p for p in profiles if p in PROFILES]
    initial_roster = [p for p in source["players"] if p.get("entryRound", 1) <= 1]
    numbers = [p.get("pairingNumber", p.get("seed")) for p in initial_roster]
    tpn_complete = bool(numbers) and set(numbers) == set(range(1, len(numbers) + 1))
    rounds_known = tracking.get("roundsKnown", not tracking.get("enabled", False))
    manual = any(v.get("points", 0) and v["round"] <= settings["maxRounds"] for p in initial_roster for v in p.get("virtualPoints", []))
    announced = tracking.get("acceleration")
    configured = source.get("acceleration", announced if announced in {"none", "baku", "manual"} else "none")
    if isinstance(configured, dict) and set(configured) != {"method"}:
        return [], ["Custom acceleration overrides were retained and not replaced with inferred standard schedules."]
    configured = configured.get("method", "none") if isinstance(configured, dict) else configured
    if configured not in {"none", "baku", "manual"}:
        return [], ["The configured acceleration method is outside the supported inference hypotheses."]
    manual = manual or configured == "manual"
    assumptions, candidates = [], []
    for profile in profiles:
        base = normalize_rules({"profile": profile})
        base.update(rules)
        base["profile"] = profile
        if profile != rules["profile"]:
            base.update(pairingOrder="pairing-number" if profile == "fide-dutch" else "rating", candidateCount=1 if profile == "fide-dutch" else 3)
        base = normalize_rules(base)
        initial_known = known.get("firstRoundColor") == "known" or ("firstRoundColor" not in known and tracking.get("firstRoundColor") in {"W", "B"})
        initial = [base["firstRoundColor"]] if initial_known else [base["firstRoundColor"], "B" if base["firstRoundColor"] == "W" else "W"]
        methods = [base["usColorMethod"]]
        shifts = [base["usTranspositionStyle"]]
        if profile == "us-chess":
            if known.get("usColorMethod") != "known":
                methods += [value for value in ("look-ahead", "top-down") if value not in methods]
            if known.get("usTranspositionStyle") != "known":
                shifts += [value for value in ("shift", "direct-swap") if value not in shifts]
        acceleration_state = settings["eventKnowledge"].get("acceleration", known.get("acceleration"))
        acceleration_known = acceleration_state == "known" if acceleration_state is not None else tracking.get("acceleration") in {"none", "baku", "manual"}
        if acceleration_known:
            accelerations = [configured]
        elif manual and configured != "baku":
            accelerations = ["manual"]
        elif profile == "fide-dutch" and rounds_known and tpn_complete:
            preferred = configured if configured in {"none", "baku"} else "none"
            accelerations = [preferred, "baku" if preferred == "none" else "none"]
        else:
            # Preserve a selected unsupported Baku hypothesis as blocked. A
            # missing prerequisite is not evidence for ordinary pairings.
            accelerations = [configured]
            if profile == "fide-dutch":
                assumptions.append("Baku acceleration was not tested: a confirmed event length and complete original consecutive TPNs are required.")
        for color, method, shift, acceleration in product(initial, methods, shifts, accelerations):
            candidate_rules = normalize_rules({**base, "firstRoundColor": color, "usColorMethod": method, "usTranspositionStyle": shift})
            value = {"rules": candidate_rules, "acceleration": acceleration}
            identifier = hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
            input_issues = []
            if acceleration == "baku":
                if profile != "fide-dutch":
                    input_issues.append("Automatic Baku requires the native FIDE Dutch procedure; the selected acceleration was not replaced with none.")
                if not rounds_known:
                    input_issues.append("Confirm the event length before evaluating the selected Baku hypothesis.")
                if not tpn_complete:
                    input_issues.append("The selected Baku hypothesis requires complete original consecutive TPNs; they were not invented.")
                if manual:
                    input_issues.append("Automatic Baku cannot be combined with declared manual virtual points.")
            elif acceleration == "none" and manual:
                input_issues.append("The known no-acceleration setting conflicts with declared manual virtual points.")
            candidates.append({"id": identifier, **value, "metrics": _metrics(), "rounds": [], "status": "unassessed", "issues": [], "inputIssues": input_issues})
    return candidates, list(dict.fromkeys(assumptions))


def _prefix(source, target_round, acceleration):
    """Use history before Rr and only setup effective by Rr; never observed Rr outcomes."""
    view = {key: deepcopy(source[key]) for key in SETUP_KEYS if key in source}
    view.update(completedRounds=target_round - 1, warnings=[], players=[], prohibitedPairs=[], forcedPairs=[])
    view["sourceSettings"] = {key: deepcopy(value) for key, value in source.get("sourceSettings", {}).items() if key in SOURCE_SETUP}
    if acceleration in {"baku", "manual"}:
        view["acceleration"] = acceleration
    for original in source["players"]:
        if original.get("entryRound", 1) > target_round:
            continue
        player = {key: deepcopy(original[key]) for key in PLAYER_SETUP if key in original}
        player["results"] = [deepcopy(record) for record in original.get("results", []) if record["round"] < target_round]
        player["entryRound"] = original.get("entryRound", 1)
        player["active"] = True
        withdrawal = original.get("withdrawnAfterRound")
        if withdrawal is not None and withdrawal < target_round:
            player["withdrawnAfterRound"], player["active"] = withdrawal, False
        if original.get("reentryOf"):
            player["reentryOf"] = original["reentryOf"]
        player["scheduledByes"] = [deepcopy(value) for value in original.get("scheduledByes", []) if value["round"] <= target_round]
        player["virtualPoints"] = [deepcopy(value) for value in original.get("virtualPoints", []) if acceleration == "manual" and value["round"] <= target_round]
        view["players"].append(player)
    if source.get("replayKnownRestrictions") is True:
        identifiers = {p["id"] for p in view["players"]}
        for field in ("prohibitedPairs", "forcedPairs"):
            for pair in source.get(field, []):
                values = list(pair.values()) if isinstance(pair, dict) else pair
                if all(identifier in identifiers for identifier in values):
                    view[field].append(deepcopy(pair))
    return validate_tournament(view)


def _observed(source, target_round):
    players = {p["id"]: p for p in source["players"]}
    histories = {identifier: [r for r in p.get("results", []) if r["round"] == target_round] for identifier, p in players.items()}
    pairs, byes, excluded, seen = [], [], [], set()
    for identifier, rows in histories.items():
        if len(rows) != 1:
            if rows:
                excluded.append("Duplicate round assignments for " + identifier)
            continue
        row = rows[0]
        opponent = row.get("opponentId")
        if opponent:
            key = frozenset((identifier, opponent))
            if key in seen:
                continue
            seen.add(key)
            reverse_rows = histories.get(opponent, [])
            if (identifier == opponent or len(reverse_rows) != 1 or reverse_rows[0].get("opponentId") != identifier
                    or row.get("availabilityUnknown") or reverse_rows[0].get("availabilityUnknown")
                    or row["result"] in {"BYE", "HBYE", "ZERO"} or reverse_rows[0]["result"] in {"BYE", "HBYE", "ZERO"}):
                excluded.append("Nonreciprocal or invalid observed board for " + identifier)
                continue
            if any(players[value].get("entryRound", 1) > target_round or players[value].get("withdrawnAfterRound", source["rounds"]) < target_round for value in key):
                excluded.append("Observed board contradicts the declared participation interval.")
                continue
            ca, cb = row.get("color"), reverse_rows[0].get("color")
            orientation = (identifier, opponent) if ca == "W" and cb == "B" else (opponent, identifier) if ca == "B" and cb == "W" else None
            pairs.append({"players": sorted(key), "whiteId": orientation[0] if orientation else None, "blackId": orientation[1] if orientation else None})
        elif row["result"] == "BYE" and not row.get("availabilityUnknown") and players[identifier].get("entryRound", 1) <= target_round <= players[identifier].get("withdrawnAfterRound", source["rounds"]):
            byes.append({"playerId": identifier, "points": row.get("points", POINTS["BYE"])})
    return {"round": target_round, "pairs": pairs, "byes": byes, "excluded": excluded,
            "opponentObserved": len(pairs), "colorObserved": sum(row["whiteId"] is not None for row in pairs), "byeObserved": len(byes)}


def _truncated(outcome):
    messages = " ".join(outcome.get("warnings", [])).casefold()
    return (outcome.get("blockingReason") == "search-limit" or "reached its budget" in messages or "exceeded its execution" in messages
            or any(_truncated(phase.get("forecast", {})) for phase in outcome.get("phaseForecasts", [])))


def _compare(observation, outcome):
    metrics = _metrics()
    pairs = {frozenset((board["white"]["id"], board["black"]["id"])): (board["white"]["id"], board["black"]["id"]) for board in outcome.get("pairings", [])}
    for row in observation["pairs"]:
        prediction = pairs.get(frozenset(row["players"]))
        metrics["opponentComparable"] += 1
        metrics["opponentMatched"] += int(prediction is not None)
        if prediction is not None and row["whiteId"] is not None:
            metrics["colorComparable"] += 1
            metrics["colorMatched"] += int(prediction == (row["whiteId"], row["blackId"]))
    awards = {bye["player"]["id"]: bye["points"] for bye in outcome.get("byes", [])}
    if outcome.get("bye"):
        awards[outcome["bye"]["id"]] = outcome.get("byePoints", 1)
    for row in observation["byes"]:
        metrics["byeComparable"] += 1
        metrics["byeMatched"] += int(awards.get(row["playerId"]) == row["points"])
    return metrics


def _rate(metrics, kind):
    return Fraction(metrics[kind + "Matched"], metrics[kind + "Comparable"]) if metrics[kind + "Comparable"] else Fraction(-1)


def infer_settings(tournament, rules, *, settings=None, forecast_fn=None):
    """Rank historical fit, retaining ambiguity and every unassessed hypothesis."""
    started = time.perf_counter()
    source, rules = validate_tournament(tournament), normalize_rules(rules)
    saved = deepcopy(source.get("forecastSettings", {}))
    if not isinstance(saved, dict) or settings is not None and not isinstance(settings, dict):
        raise ValueError("Inference settings must be an object.")
    explicit = settings or {}
    merged = {**saved, **explicit}
    for key in ("ruleKnowledge", "eventKnowledge"):
        if not isinstance(saved.get(key, {}), dict) or not isinstance(explicit.get(key, {}), dict):
            raise ValueError("Knowledge settings must be objects.")
        merged[key] = {**saved.get(key, {}), **explicit.get(key, {})}
    if "budgetMillis" not in explicit and isinstance(merged.get("budgetMillis"), int):
        merged["budgetMillis"] = min(8000, merged["budgetMillis"])
    options = _options(merged)
    call = forecast_fn or forecast
    observations = [_observed(source, rnd) for rnd in range(1, min(source["completedRounds"], source["rounds"], options["maxRounds"]) + 1)]
    observations = [row for row in observations if row["opponentObserved"] or row["byeObserved"]]
    rounds_used = [row["round"] for row in observations]
    candidates, notes = _hypotheses(source, rules, options)
    selected = candidates[:options["maxHypotheses"]]
    for candidate in candidates:
        candidate["rounds"] = [{"round": row["round"], "status": "unassessed", "metrics": _metrics(), "issues": [],
                                "opponentObserved": row["opponentObserved"], "colorObserved": row["colorObserved"], "byeObserved": row["byeObserved"]} for row in observations]
    with execution_budget(options["budgetMillis"] / 1000):
        limit = deadline()
        for index, observation in enumerate(observations):
            for candidate in selected:
                if limit is not None and time.perf_counter() >= limit:
                    break
                row = candidate["rounds"][index]
                if candidate["inputIssues"]:
                    row.update(status="blocked", issues=list(candidate["inputIssues"]))
                    continue
                try:
                    view = _prefix(source, observation["round"], candidate["acceleration"])
                    prediction = call(view, candidate["rules"])
                    if prediction.get("status") != "ok" or _truncated(prediction):
                        row.update(status="blocked", issues=prediction.get("issues", []) or ["Calculation incomplete or search budget reached."])
                    else:
                        row.update(status="compared", metrics=_compare(observation, prediction))
                        row["inputHash"] = prediction.get("inputHash")
                except (ValueError, KeyError, TypeError, OSError) as exc:
                    row.update(status="blocked", issues=[str(exc)])
                for key in METRIC_KEYS:
                    candidate["metrics"][key] += row["metrics"][key]
    total_evidence = sum(row["opponentObserved"] + row["byeObserved"] for row in observations)
    for candidate in candidates:
        assessed = sum(row["status"] == "compared" for row in candidate["rounds"])
        attempted = sum(row["status"] != "unassessed" for row in candidate["rounds"])
        candidate["roundsAssessed"], candidate["roundsAttempted"] = assessed, attempted
        candidate["status"] = "complete" if assessed and assessed == len(observations) else "partial" if assessed else "blocked" if attempted else "unassessed"
        candidate["coveragePercent"] = round(100 * (candidate["metrics"]["opponentComparable"] + candidate["metrics"]["byeComparable"]) / total_evidence, 2) if total_evidence else 0
        candidate["issues"] = list(dict.fromkeys(issue for row in candidate["rounds"] for issue in row["issues"]))
        for kind in ("opponent", "color", "bye"):
            value = _rate(candidate["metrics"], kind)
            candidate["metrics"][kind + "AgreementPercent"] = round(float(value) * 100, 2) if value >= 0 else None
    def rank_key(candidate):
        metrics = candidate["metrics"]
        return (-candidate["roundsAssessed"], -metrics["opponentComparable"], -metrics["byeComparable"], -_rate(metrics, "opponent"), -_rate(metrics, "color"), -_rate(metrics, "bye"))
    candidates.sort(key=lambda candidate: (rank_key(candidate), candidate["id"]))
    last_key, rank = None, 0
    for index, candidate in enumerate(candidates, 1):
        key = rank_key(candidate)
        if key != last_key:
            rank = index
        candidate["rank"] = rank if candidate["roundsAssessed"] else None
        last_key = key
    assumptions = [
        "Current reviewed pairing ratings and original starting numbers are treated as initial inputs; their historical revisions are not inferred.",
        "A forecast for round r uses results strictly before r. The observed round-r outcome is never supplied to its pairing calculation.",
        "Undated inactive flags, snapshot totals, future entries/reentries and future withdrawal boundaries are excluded from historical inputs.",
        "Declared bye requests, manual virtual points and dated participation boundaries effective by each round are treated as known then; announcement times are unavailable.",
        "Only the first prescribed forecast candidate is graded; no best-fitting alternative is selected after inspecting observed assignments.",
        "Missing reciprocal assignments are excluded; missing colors permit opponent-only comparison. Color agreement is conditional on matching opponents.",
        "Coverage and comparable evidence precede agreement rate in ranking. Equal ranks remain tied; agreement is not a probability or confirmation.",
    ] + notes
    assessed_hypotheses = sum(candidate["roundsAttempted"] > 0 for candidate in candidates)
    complete = bool(observations and candidates) and all(candidate["status"] == "complete" for candidate in candidates)
    return {"version": 1, "status": "ranked" if complete else "partial" if any(candidate["roundsAssessed"] for candidate in candidates) else "unavailable",
            "roundsUsed": rounds_used, "candidates": candidates, "assumptions": list(dict.fromkeys(assumptions)),
            "observed": [{key: row[key] for key in ("round", "opponentObserved", "colorObserved", "byeObserved", "excluded")} for row in observations],
            "limits": {"maxHypotheses": options["maxHypotheses"], "maxRounds": options["maxRounds"], "budgetMillis": options["budgetMillis"],
                       "hypothesesTotal": len(candidates), "hypothesesAssessed": assessed_hypotheses, "complete": complete,
                       "elapsedMillis": round((time.perf_counter() - started) * 1000)},
            "notice": "Historical agreement ranks supported hypotheses. It does not identify the arbiter's settings with certainty; tied and untested explanations remain possible."}

