"""Official ordered priorities and supported controls; not additive weights."""
from copy import deepcopy

US, DUTCH, CUSTOM = "us-chess", "fide-dutch", "fide-constraints"
ALL = [US, DUTCH, CUSTOM]
US_SOURCE = "https://new.uschess.org/sites/default/files/media/documents/us-chess-rule-book-online-2026.pdf"
FIDE_SOURCE = "https://handbook.fide.com/chapter/C0403202602"
FIDE_APPROVED = "https://doc.fide.com/docs/DOC/2025_3FC/CM3-202517.pdf"


def profile_defaults(profile=US):
    """Overrides for the shared ordinary baseline; independent on every call."""
    if profile not in ALL:
        raise ValueError("Unknown pairing procedure.")
    return {"pairingOrder": "pairing-number", "candidateCount": 1} if profile == DUTCH else {}


def _priority(identifier, rank, label, hard=False, description=""):
    return {"id": identifier, "rank": rank, "label": label, "hard": hard, "editable": False, "description": description}


_US_PRIORITIES = [
    _priority("27A1", 1, "Avoid repeat played opponents", True),
    _priority("27A2", 2, "Pair equal scores"),
    _priority("27A3", 3, "Pair upper half against lower half"),
    _priority("27A4", 4, "Equalize colors"),
    _priority("27A5", 5, "Alternate colors"),
]
_DUTCH_LABELS = [
    "No repeat played opponents", "Eligible pairing-bye recipient", "Non-topscorer absolute color compatibility",
    "Complete the remaining round", "Lowest eligible bye score", "Fewest downfloaters", "Lowest downfloater scores",
    "Next bracket satisfies C1-C7", "Bye recipient's fewest unplayed games", "Fewest topscorer color imbalances",
    "Fewest topscorer repeated-color series", "Fewest unmet color preferences", "Fewest unmet strong color preferences",
    "Fewest repeated downfloats from last round", "Fewest repeated upfloats from last round",
    "Fewest repeated downfloats from two rounds ago", "Fewest repeated upfloats from two rounds ago",
    "Smallest last-round repeated-downfloat score gaps", "Smallest last-round repeated-upfloat score gaps",
    "Smallest earlier repeated-downfloat score gaps", "Smallest earlier repeated-upfloat score gaps",
]
_PROFILES = {
    US: {"label": "US Chess - ordered Swiss", "ruleEdition": "US Chess 2026-01-01", "semantics": "ordered-priorities", "priorities": _US_PRIORITIES,
         "priorityNote": "27A1-27A5 give the ordinary order. Specific 29E5 color exceptions and selected variations can change a local choice; these are explicit controls, not additive weights.",
         "sources": [{"title": "US Chess 2026 rules, chapters 27-29", "url": US_SOURCE}],
         "limitations": ["Complex mixed exchange/float cycles remain unsupported; conservative shifts can omit alternatives.", "Search completion applies to the implemented procedure, not every director-permitted pairing."]},
    DUTCH: {"label": "FIDE Dutch - pinned engine", "ruleEdition": "FIDE Dutch 2026-02-01", "semantics": "ordered-priorities",
            "priorities": [_priority("C" + str(i), i, label, i <= 3) for i, label in enumerate(_DUTCH_LABELS, 1)],
            "priorityNote": "C1-C3 are absolute; C4 requires completion. Compare C5-C21 in order, then the prescribed candidate-generation order. Native topscorer exceptions and color allocation are fixed rules.",
            "sources": [{"title": "FIDE Dutch effective 1 February 2026", "url": FIDE_SOURCE}, {"title": "Council-approved Swiss rules, 28 October 2025", "url": FIDE_APPROVED}],
            "limitations": ["Fully specified inputs produce one prescribed pairing; criteria ties are resolved by the prescribed generation sequence.", "Native engine availability and adapter input limits still apply."]},
    CUSTOM: {"label": "Custom constraint forecast", "ruleEdition": None, "semantics": "custom-objective", "priorities": [],
             "priorityNote": "Exploratory matching uses the custom optimizer. It is not an official US Chess or Dutch procedure.",
             "sources": [], "limitations": ["Cannot issue as a standard managed Swiss round."]},
}


def _control(key, label, type_, profiles, default, *, options=None, help_="", kind="discretion", scenario=True, alternatives=None, **extra):
    item = {"key": key, "label": label, "type": type_, "profiles": profiles, "default": default,
            "defaults": {profile: (profile if key == "profile" else profile_defaults(profile).get(key, default)) for profile in ALL},
            "kind": kind, "help": help_, "scenarioEligible": scenario, "typicalAlternatives": alternatives or [],
            "supportedByProfile": {profile: profile in profiles for profile in ALL}, "lockedByProfile": {profile: profile not in profiles for profile in ALL}}
    if options is not None:
        item["options"] = [{"value": value, "label": text, **({"profiles": rest[0]} if rest else {})} for value, text, *rest in options]
    item.update(extra)
    return item


_CONTROLS = [
    _control("profile", "Pairing procedure", "select", ALL, US, kind="procedure", options=[(US, "US Chess ordered Swiss"), (DUTCH, "FIDE Dutch pinned engine"), (CUSTOM, "Custom constraint forecast")], help_="Confirm the actual procedure; hypotheses retain their own rules."),
    _control("avoidRematches", "Avoid repeat played opponents", "boolean", [US, CUSTOM], True, kind="custom", alternatives=[True], help_="Ordinary baseline on. Disabling is a departure blocked for managed standard rounds."),
    _control("pairingOrder", "Player order within score groups", "select", [US, CUSTOM], "rating", options=[("rating", "Pairing rating, then definitive starting number"), ("pairing-number", "Definitive pairing number")], alternatives=["rating"], help_="Dutch uses original TPNs. Standings rank is not an original pairing number."),
    _control("firstRoundColor", "Initial top-seed color", "select", ALL, "W", options=[("W", "White"), ("B", "Black")], alternatives=["W", "B"], help_="White is a hypothesis until the actual draw is confirmed."),
    _control("colorPolicy", "Color policy", "select", [US, CUSTOM], "us-chess", options=[("us-chess", "Ordinary US Chess priorities", [US]), ("strict", "Custom hard color limits", [US, CUSTOM])], alternatives=["us-chess"], help_="Custom strict limits can exclude ordinary US pairings. Dutch applies native criteria."),
    _control("strictColors", "Enforce custom hard color limits", "boolean", [US, CUSTOM], True, kind="custom", alternatives=[True], enabledWhen={"colorPolicy": "strict"}, help_="Ordinary US entitlement and native Dutch criteria remain separate."),
    _control("maxColorImbalance", "Maximum custom color imbalance", "number", [US, CUSTOM], 2, min=1, max=6, step=1, kind="custom", alternatives=[2], enabledWhen={"colorPolicy": "strict", "strictColors": True}, help_="Applies only under the custom strict policy."),
    _control("maxConsecutiveColors", "Maximum custom same-color series", "number", [US, CUSTOM], 2, min=1, max=6, step=1, kind="custom", alternatives=[2], enabledWhen={"colorPolicy": "strict", "strictColors": True}, help_="Not an independent official-rule weight."),
    _control("usColorMethod", "US color-adjustment method", "select", [US], "look-ahead", options=[("look-ahead", "Look ahead"), ("top-down", "Top down - 29E6b")], alternatives=["look-ahead", "top-down"], help_="Look-ahead is the app's ordinary baseline; confirm the selected variation."),
    _control("usTranspositionStyle", "US transposition method", "select", [US], "shift", options=[("shift", "Shift intervening players"), ("direct-swap", "Direct swap")], alternatives=["shift", "direct-swap"], help_="Use the method selected consistently by the director or pairing program."),
    _control("usColorAlternationLimit", "US alternation-switch rating limit", "number", [US], 80, min=0, max=1000, step=1, alternatives=[80], help_="Ordinary baseline 80. A custom value changes the modeled procedure."),
    _control("usColorEqualizationLimit", "US equalization-switch rating limit", "number", [US], 200, min=0, max=1000, step=1, alternatives=[200], help_="Ordinary baseline 200; compare exchanged players, not eventual opponents."),
    _control("usEqualizationPriority", "US equalization-over-ratings variation", "boolean", [US], False, alternatives=[False, True], help_="29E5h variation; off in the ordinary baseline."),
    _control("allowLastRoundExceptions", "US last-round prize-contender series exception", "boolean", [US], False, alternatives=[False], help_="Needs explicit prize-contender inputs and an ordinary search first. Dutch exceptions are native rules."),
    _control("byePoints", "Pairing-allocated bye points", "select", ALL, 1, options=[(1, "1 point"), (.5, "Half point"), (0, "0 points")], alternatives=[1], help_="Use the announced award. Dutch requires a constant historical allocated-bye award."),
    _control("allowRepeatBye", "Override repeat-bye eligibility", "boolean", [US, CUSTOM], False, kind="custom", alternatives=[False], help_="A flagged departure; cannot issue as a managed standard Swiss round."),
    _control("teamPolicy", "Team or club separation", "select", ALL, "off", options=[("off", "No team separation"), ("prefer", "Prefer different teams", [US, CUSTOM]), ("forbid", "Prohibit same-team pairings")], alternatives=["off"], help_="Use an announced restriction. Native Dutch supports prohibitions, not soft preferences."),
    _control("searchMillis", "Engine time budget (ms)", "number", ALL, 1200, min=50, max=5000, step=50, kind="execution", scenario=False, help_="Execution budget changes assessed coverage, not official priorities. Native execution also observes the analysis deadline."),
    _control("maxNodes", "Maximum search nodes", "number", [US, CUSTOM], 100000, min=100, max=500000, step=100, kind="execution", scenario=False, help_="Bounds procedural/custom search; does not change native Dutch decisions."),
    _control("candidateCount", "Candidate quota", "number", [US, CUSTOM], 3, min=1, max=5, step=1, kind="execution", scenario=False, help_="Candidates are not probabilities. Native Dutch returns one prescribed result."),
]


def rule_catalog(profile=None):
    """Return independent JSON-safe metadata, optionally one profile record."""
    if profile is not None and profile not in ALL:
        raise ValueError("Unknown pairing procedure.")
    profiles = _PROFILES if profile is None else {profile: _PROFILES[profile]}
    return deepcopy({"version": 1, "semantics": "ordered-priorities", "profiles": profiles, "controls": _CONTROLS,
                     "notice": "Official procedure priorities are ordered criteria, not additive weights."})


def supported_options(control, profile):
    if profile not in control.get("profiles", []):
        return []
    return deepcopy([option for option in control.get("options", []) if profile in option.get("profiles", ALL)])


