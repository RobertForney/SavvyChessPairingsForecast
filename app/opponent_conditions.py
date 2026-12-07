"""Observed routes to opponents, without inventing general pairing rules."""
from collections import defaultdict
from copy import deepcopy
import json


def opponent_conditions(focus_id, observations, pending, names, *, complete=False, max_examples=3):
    """Keep complete witnessed conjunctions; never infer a guarantee from samples."""
    if not focus_id:
        return None
    if isinstance(max_examples, bool) or not isinstance(max_examples, int) or not 1 <= max_examples <= 10:
        raise ValueError("Use between one and ten examples per opponent.")
    names = {str(identifier): name for identifier, name in names.items()}
    groups = {}
    for observation in observations:
        codes = observation.get("results", ())
        if len(codes) != len(pending) or any(code not in {"W", "D", "L"} for code in codes):
            continue
        assignments = observation.get("assignments", {})
        by_opponent = defaultdict(list)
        for (opponent, color, kind), support in assignments.items():
            if support > 0 and kind != "unavailable":
                by_opponent[opponent].append((color, kind, support))
        description = observation.get("description", {})
        results = [{**deepcopy(game), "whiteName": names.get(str(game["whiteId"]), str(game["whiteId"])),
                    "blackName": names.get(str(game["blackId"]), str(game["blackId"])), "result": code}
                   for game, code in zip(pending, codes)]
        for opponent, choices in by_opponent.items():
            choices = sorted(choices, key=lambda item: (item[0] or '', item[1]))
            group = groups.setdefault(opponent, {"opponentId": opponent,
                "name": names.get(str(opponent), str(opponent)) if opponent is not None else "Bye",
                "observedCases": 0, "witnesses": [], "seen": set()})
            witness = {"profile": observation.get("profile", description.get("profile")),
                "rules": deepcopy(observation.get("rules", description.get("rules", {}))),
                "eventChoices": deepcopy(observation.get("eventChoices", description.get("eventChoices", {}))),
                "results": deepcopy(results), "colors": sorted({color for color, _, _ in choices if color}),
                "assignments": [{"color": color, "opponentColor": {'W': 'B', 'B': 'W'}.get(color) if kind == 'game' else None,
                                 "kind": kind, "support": float(support)} for color, kind, support in choices],
                "assignmentSupport": float(sum(support for _, _, support in choices)),
                "alternativesComplete": bool(observation.get("exhaustive", False))}
            facts = observation.get('playerFacts', {})
            if facts:
                witness['focusFacts'] = deepcopy(facts.get(str(focus_id)))
                witness['opponentFacts'] = deepcopy(facts.get(str(opponent))) if opponent is not None else None
            if description.get("participation"):
                witness["participation"] = deepcopy(description["participation"])
            key = json.dumps({k:v for k,v in witness.items() if k != "assignmentSupport"}, sort_keys=True)
            if key not in group["seen"]:
                group["observedCases"] += 1
                group["seen"].add(key)
                group["witnesses"].append(witness)
    output = []
    for group in groups.values():
        # Prefer different rule/participation contexts before near-identical routes.
        contexts = defaultdict(list)
        for witness in group["witnesses"]:
            context = json.dumps([witness["profile"], witness["rules"], witness["eventChoices"]], sort_keys=True)
            contexts[context].append(witness)
        examples = []
        while len(examples) < max_examples and any(contexts.values()):
            for rows in contexts.values():
                if rows and len(examples) < max_examples:
                    examples.append(rows.pop(0))
        output.append({"opponentId": group["opponentId"], "name": group["name"],
            "observedCases": group["observedCases"], "conditions": examples,
            "examplesTruncated": len(group["witnesses"]) > len(examples)})
    return {"playerId": focus_id, "opponents": output, "complete": bool(complete),
        "note": "Each route is a complete tested completion under its stated rules and participation assumptions. Routes are examples, not necessary or guaranteed conditions; other completions and equal-priority pairings may exist."}
