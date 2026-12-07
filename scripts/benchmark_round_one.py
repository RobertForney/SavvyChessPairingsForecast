"""Freeze a registration-only forecast or compare it with held-out pairings.

This is a benchmark utility, not a website adapter. Input JSON supplies only
reviewed registration/setup fields; the engine and its defaults stay unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.follow import new_follow, update_follow, workspace_forecast
from app.pairing import normalize_rules
from app.validation import validate_tournament


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def freeze(input_path, output_path, color):
    raw = read_json(input_path)
    if raw.get("completedRounds", 0) or any(p.get("results") for p in raw["players"]):
        raise ValueError("Use registration-only input with no completed rounds or results.")
    if any(p.get("initialScore", 0) or p.get("sourceReportedScore", 0) for p in raw["players"]):
        raise ValueError("Round-one input cannot contain scores from later standings.")
    metadata = {k: v for k, v in raw.items() if k in {
        "name", "section", "rounds", "profile", "firstRoundColor", "acceleration",
        "schedulePolicy", "mergeRound", "sourceUrl",
    }}
    metadata.setdefault("profile", "us-chess")
    metadata.setdefault("firstRoundColor", None)
    tournament = new_follow(metadata)
    fields = {"id", "name", "rating", "pairingRating", "pairingNumber", "seed",
              "usChessId", "fideId", "schedule", "schedulePairingNumber", "entryRound",
              "active", "scheduledByes", "team"}
    tournament["players"] = [
        {**{k: v for k, v in player.items() if k in fields}, "results": []}
        for player in raw["players"]
    ]
    tournament["completedRounds"] = 0
    tournament = validate_tournament(tournament)
    if raw.get("startingOrderKnown") is True:
        tournament = update_follow(tournament, {"startingOrderKnown": True})
    rules = normalize_rules({**raw.get("rules", {}),
                             "profile": raw.get("rules", {}).get("profile", metadata["profile"]),
                             "firstRoundColor": color})
    forecast = workspace_forecast(tournament, rules)
    result = {"purpose": "Registration-only first-round forecast, frozen before comparison",
              "inputFileSha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
              "tournament": tournament, "rules": rules, "forecast": forecast}
    write_json(output_path, result)
    return {"status": forecast["status"], "players": len(tournament["players"]),
            "games": len(forecast["pairings"]), "output": str(output_path)}


def compare(prediction_path, truth_path, output_path):
    artifact, truth = read_json(prediction_path), read_json(truth_path)
    forecast = artifact["forecast"]
    if forecast["round"] != 1 or truth.get("round") != 1:
        raise ValueError("This benchmark compares round one only.")
    games = forecast["pairings"]
    actual = truth["games"]
    def predicted_key(game):
        return (game.get("schedule", ""), frozenset((str(game["white"]["id"]), str(game["black"]["id"]))))
    def actual_key(game):
        return (game.get("schedule", ""), frozenset((str(game["whiteId"]), str(game["blackId"]))))
    predicted = {predicted_key(game): game for game in games}
    observed = {actual_key(game): game for game in actual}
    if len(predicted) != len(games) or len(observed) != len(actual):
        raise ValueError("Duplicate game assignments require review.")
    common = predicted.keys() & observed.keys()
    exact = [key for key in common if str(predicted[key]["white"]["id"]) == str(observed[key]["whiteId"])]
    phases = sorted({key[0] for key in predicted} | {key[0] for key in observed})
    summary = {"forecastStatus": forecast["status"], "predictedGames": len(games),
               "actualGames": len(actual), "matchedOpponentGames": len(common),
               "matchedOpponentAndColorGames": len(exact),
               "opponentRecallPercent": round(100 * len(common) / len(actual), 2) if actual else None,
               "opponentPrecisionPercent": round(100 * len(common) / len(games), 2) if games else None,
               "colorAgreementOnMatchedGamesPercent": round(100 * len(exact) / len(common), 2) if common else None,
               "predictionSha256": hashlib.sha256(prediction_path.read_bytes()).hexdigest(),
               "truthSha256": hashlib.sha256(truth_path.read_bytes()).hexdigest(),
               "phases": []}
    for phase in phases:
        summary["phases"].append({"schedule": phase,
                                  "predictedGames": sum(key[0] == phase for key in predicted),
                                  "actualGames": sum(key[0] == phase for key in observed),
                                  "matchedOpponentGames": sum(key[0] == phase for key in common),
                                  "matchedOpponentAndColorGames": sum(key[0] == phase for key in exact)})
    rows = []
    for game in actual:
        key = actual_key(game)
        candidate = predicted.get(key)
        rows.append({**game, "opponentsMatch": candidate is not None,
                     "colorsMatch": bool(candidate and str(candidate["white"]["id"]) == str(game["whiteId"]))})
    result = {"summary": summary, "actualGames": rows,
              "unmatchedPredictedGames": [game for key, game in predicted.items() if key not in observed],
              "actualByes": truth.get("byes", []),
              "predictedRequestedByes": forecast.get("requestedByes", []),
              "predictedAllocatedByes": forecast.get("byes", [])}
    write_json(output_path, result)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("freeze")
    command.add_argument("input", type=Path)
    command.add_argument("output", type=Path)
    command.add_argument("--color", choices=("W", "B"), default="W")
    command = commands.add_parser("compare")
    command.add_argument("prediction", type=Path)
    command.add_argument("truth", type=Path)
    command.add_argument("output", type=Path)
    args = parser.parse_args()
    result = freeze(args.input, args.output, args.color) if args.command == "freeze" else compare(args.prediction, args.truth, args.output)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
