"""Validated, explicit hypotheses for read-only forecast sensitivity analysis."""
from copy import deepcopy
import hashlib
import json
import math


def forecast_fingerprint(tournament, rules):
    """Include evidence and hypotheses; never use a scenario as saved history."""
    return hashlib.sha256(json.dumps({"tournament": tournament, "rules": rules}, sort_keys=True,
                                    separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def normalize_forecast_settings(raw=None):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Forecast settings must be an object.")
    allowed = {"ruleKnowledge", "ruleAlternatives", "eventKnowledge", "eventAlternatives", "includeMissingResults", "maxScenarios", "budgetMillis"}
    if set(raw) - allowed:
        raise ValueError("Unknown forecast analysis setting: " + ", ".join(sorted(set(raw) - allowed)))
    from .pairing import DEFAULT_RULES, normalize_rules
    from .rule_catalog import rule_catalog
    controls = {control["key"]: control for control in rule_catalog()["controls"]}
    valid_keys = set(DEFAULT_RULES)
    knowledge, alternatives = raw.get("ruleKnowledge", {}), raw.get("ruleAlternatives", {})
    if not isinstance(knowledge, dict) or not isinstance(alternatives, dict):
        raise ValueError("Rule knowledge and plausible alternatives must be objects.")
    if (set(knowledge) | set(alternatives)) - valid_keys:
        raise ValueError("Unknown rule in the forecast hypotheses.")
    if any(value not in {"known", "assumed"} for value in knowledge.values()):
        raise ValueError("Mark a rule as known or assumed.")
    cleaned = {}
    for key, values in alternatives.items():
        control = controls.get(key, {})
        if key != "profile" and not control.get("scenarioEligible", False):
            raise ValueError(f"{key} is not a supported uncertainty dimension.")
        if not isinstance(values, list) or not values or len(values) > 8:
            raise ValueError("Use between one and eight plausible values per uncertain rule.")
        checked = []
        for value in values:
            if key == "profile":
                if value not in {"us-chess", "fide-dutch"}:
                    raise ValueError("Confidence analysis supports US Chess and FIDE Dutch procedures.")
            elif control.get("type") == "boolean":
                if not isinstance(value, bool):
                    raise ValueError(f"{key} alternatives must be true or false.")
            elif control.get("type") == "number":
                if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
                        or int(value) != value or not control.get("min", -math.inf) <= value <= control.get("max", math.inf)):
                    raise ValueError(f"{key} alternative is outside its supported whole-number range.")
            else:
                options = [option["value"] for option in control.get("options", [])]
                if options and not any(type(value) is type(option) and value == option for option in options):
                    raise ValueError(f"Unsupported alternative for {key}.")
            normalized = normalize_rules({key: value})[key]
            if normalized != value or type(normalized) is bool and type(value) is not bool:
                raise ValueError(f"Unsupported alternative for {key}.")
            if not any(type(value) is type(other) and value == other for other in checked):
                checked.append(value)
        cleaned[key] = checked
    result = {"ruleKnowledge": deepcopy(knowledge), "ruleAlternatives": cleaned,
              "eventKnowledge": deepcopy(raw.get("eventKnowledge", {})), "eventAlternatives": deepcopy(raw.get("eventAlternatives", {})),
              "includeMissingResults": raw.get("includeMissingResults", True),
              "maxScenarios": raw.get("maxScenarios", 48), "budgetMillis": raw.get("budgetMillis", 8000)}
    if not isinstance(result["eventKnowledge"], dict) or not isinstance(result["eventAlternatives"], dict):
        raise ValueError("Event knowledge and alternatives must be objects.")
    if (set(result["eventKnowledge"]) | set(result["eventAlternatives"])) - {"acceleration"}:
        raise ValueError("Only supported acceleration models are event uncertainty controls.")
    if any(not isinstance(value, str) or value not in {"known", "assumed"} for value in result["eventKnowledge"].values()):
        raise ValueError("Mark acceleration as known or assumed.")
    for key, values in result["eventAlternatives"].items():
        if not isinstance(values, list) or not 1 <= len(values) <= 2 or any(not isinstance(value, str) or value not in {"none", "baku"} for value in values):
            raise ValueError("Acceleration alternatives must use none and/or native FIDE Baku.")
        result["eventAlternatives"][key] = list(dict.fromkeys(values))
    if not isinstance(result["includeMissingResults"], bool):
        raise ValueError("Missing-result analysis must be true or false.")
    for key, low, high in (("maxScenarios", 1, 96), ("budgetMillis", 100, 10000)):
        value = result[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or int(value) != value or not low <= value <= high:
            raise ValueError(f"{key} must be a whole number from {low} to {high}.")
        result[key] = int(value)
    return result
