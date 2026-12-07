"""Bounded sensitivity analysis; support percentages are not calibrated likelihoods."""
from __future__ import annotations
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
import time
from .pairing import DEFAULT_RULES, PLAYED_RESULTS, normalize_rules
from .execution import execution_budget

SUPPORTED_PROFILES = {'us-chess', 'fide-dutch'}
DEFAULT_SETTINGS = {'ruleKnowledge': {}, 'ruleAlternatives': {}, 'eventKnowledge': {}, 'eventAlternatives': {}, 'includeMissingResults': True,
                    'maxScenarios': 48, 'budgetMillis': 8000}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _pct(value):
    return round(float(value) * 100, 2)


def _count(value):
    return value if value <= 9007199254740991 else str(value)


def _unique(values):
    seen, result = set(), []
    for value in values:
        key = json.dumps(value, sort_keys=True, allow_nan=False)
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _settings(raw):
    if raw is None:
        return deepcopy(DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        raise ValueError('Forecast settings must be an object.')
    result = {**deepcopy(DEFAULT_SETTINGS), **deepcopy(raw)}
    for key in ('ruleKnowledge', 'ruleAlternatives', 'eventKnowledge', 'eventAlternatives'):
        if not isinstance(result[key], dict):
            raise ValueError(f'{key} must be an object.')
    if any(value not in {'known', 'assumed'} for value in result['ruleKnowledge'].values()):
        raise ValueError('Rule knowledge must be known or assumed.')
    if not isinstance(result['includeMissingResults'], bool):
        raise ValueError('Missing-results analysis must be true or false.')
    for key, low, high in (('maxScenarios', 1, 96), ('budgetMillis', 100, 10000)):
        value = result[key]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f'{key} must be a whole number from {low} through {high}.')
    for key, values in result['ruleAlternatives'].items():
        if key not in DEFAULT_RULES or not isinstance(values, list) or not 1 <= len(values) <= 8:
            raise ValueError('Rule alternatives need a supported setting and one through eight values.')
        result['ruleAlternatives'][key] = _unique(values)
    if (set(result['eventKnowledge']) | set(result['eventAlternatives'])) - {'acceleration'}:
        raise ValueError('Acceleration is the only supported event uncertainty setting.')
    if any(value not in {'known', 'assumed'} for value in result['eventKnowledge'].values()):
        raise ValueError('Event knowledge must be known or assumed.')
    for key, values in result['eventAlternatives'].items():
        if not isinstance(values, list) or not 1 <= len(values) <= 2 or any(value not in {'none', 'baku'} for value in values):
            raise ValueError('Acceleration alternatives must use none and/or baku.')
        result['eventAlternatives'][key] = _unique(values)
    return result


def _catalog_controls():
    try:
        from .rule_catalog import rule_catalog
    except ImportError as exc:
        if exc.name != 'app.rule_catalog':
            raise
        return [{'key': 'firstRoundColor', 'profiles': sorted(SUPPORTED_PROFILES),
                 'scenarioEligible': True, 'typicalAlternatives': ['W', 'B']},
                {'key': 'usColorMethod', 'profiles': ['us-chess'],
                 'scenarioEligible': True, 'typicalAlternatives': ['look-ahead', 'top-down']},
                {'key': 'usTranspositionStyle', 'profiles': ['us-chess'],
                 'scenarioEligible': True, 'typicalAlternatives': ['shift', 'direct-swap']}]
    catalog = rule_catalog()
    return catalog.get('controls', []) if isinstance(catalog, dict) else catalog


def _event_axes(tournament, profile, settings):
    tracking = tournament.get('tracking', {})
    explicit = settings['eventKnowledge'].get('acceleration')
    announced = tracking.get('acceleration', 'unknown' if tracking.get('enabled') else None)
    known = explicit == 'known' or explicit is None and announced in {'none', 'baku', 'manual'}
    unknown = announced == 'unknown' or explicit == 'assumed'
    if known or not unknown:
        return [], []
    method = tournament.get('acceleration', 'none')
    if isinstance(method, dict):
        if method.get('method') == 'baku' and set(method) != {'method'}:
            return [], ['Custom acceleration overrides are retained; they are not silently replaced with standard native Baku hypotheses.']
        method = method.get('method', 'none')
    manual = method == 'manual' or any(v.get('points', 0) for p in tournament.get('players', []) for v in p.get('virtualPoints', []))
    if manual:
        return [], ['Reviewed manual virtual points are retained; unknown alternative acceleration schedules were not invented.']
    if profile != 'fide-dutch':
        return [], ['Unknown US Chess acceleration schedules are not enumerated; none/Baku sensitivity requires native FIDE Dutch.']
    if not tracking.get('roundsKnown', not tracking.get('enabled')):
        return [], ['Confirm the event length before analysing native Baku acceleration.']
    players = tournament.get('players', [])
    numbers = [p.get('pairingNumber', p.get('seed')) for p in players]
    if not numbers or any(isinstance(n, bool) or not isinstance(n, int) for n in numbers) or set(numbers) != set(range(1, len(players) + 1)):
        return [], ['Native Baku sensitivity needs complete consecutive original pairing numbers; unknown starting numbers were not invented.']
    if method not in {'none', 'baku'}:
        return [], ['The configured acceleration method cannot be replaced by a none/Baku hypothesis.']
    values = _unique([method] + settings['eventAlternatives'].get('acceleration', ['none', 'baku']))
    if len(values) < 2:
        return [], ['Acceleration is assumed; only its selected value was declared, so other schedules were not assessed.']
    return [('acceleration', values)], []


def _apply_event_choices(tournament, choices):
    for item in tournament.get('_projectionParticipation', []):
        key = f"participation:{item['round']}:{item['playerId']}"
        choice = choices.get(key)
        if choice is None:
            continue
        player = next(p for p in tournament['players'] if p['id'] == item['playerId'])
        if any(r['round'] == item['round'] for r in player.get('results', [])):
            raise ValueError('A participation hypothesis cannot replace a published assignment.')
        if choice == 'withdrawn':
            player['withdrawnAfterRound'] = item['round'] - 1
        elif choice in {'zero', 'half', 'full'}:
            player['results'].append({'round': item['round'], 'opponentId': None, 'color': None,
                'result': {'zero': 'ZERO', 'half': 'HBYE', 'full': 'BYE'}[choice], 'played': False})
        else:
            raise ValueError('Unknown conditional participation hypothesis.')
    if 'acceleration' not in choices:
        return
    method = choices['acceleration']
    if method == 'none':
        tournament.pop('acceleration', None)
        tournament.get('sourceSettings', {}).pop('acceleration', None)
    else:
        tournament['acceleration'] = method
    if tournament.get('tracking', {}).get('enabled'):
        tournament['tracking']['acceleration'] = method

def _profile_specs(tournament, rules, settings):
    knowledge, alternatives = settings['ruleKnowledge'], settings['ruleAlternatives']
    tracking = tournament.get('tracking', {})
    profiles = [rules['profile']]
    profile_known = knowledge.get('profile', 'known' if tracking.get('profile') in SUPPORTED_PROFILES else 'assumed') == 'known'
    if not profile_known:
        profiles = _unique(profiles + alternatives.get('profile', []))
    controls = {entry.get('key', entry.get('id')): entry for entry in _catalog_controls()}
    specs, unassessed = [], []
    for profile in profiles:
        current = normalize_rules({**rules, 'profile': profile})
        axes = []
        for key in DEFAULT_RULES:
            if key == 'profile' or knowledge.get(key) == 'known':
                continue
            control = controls.get(key)
            if control is None or not control.get('scenarioEligible', False) or profile not in control.get('profiles', SUPPORTED_PROFILES):
                continue
            if key == 'firstRoundColor' and key not in knowledge and tracking.get('firstRoundColor'):
                continue
            typical = control.get('typicalAlternatives', [])
            if isinstance(typical, dict):
                typical = typical.get(profile, [])
            values = _unique([current[key]] + list(alternatives.get(key, typical) or []))
            clean = []
            for value in values:
                normalized = normalize_rules({**current, key: value})[key]
                if normalized != value:
                    raise ValueError(f'Alternative {key} value would be changed by normalization.')
                clean.append(normalized)
            if len(clean) > 1:
                axes.append((key, clean))
            elif key in alternatives or knowledge.get(key) == 'assumed':
                unassessed.append(f'{key} is assumed; only its selected value was declared, so other values were not assessed.')
        event_axes, event_reasons = _event_axes(tournament, profile, settings)
        for item in tournament.get('_projectionParticipation', []):
            event_axes.append((f"participation:{item['round']}:{item['playerId']}", ['withdrawn', 'zero', 'half', 'full']))
        unassessed.extend(event_reasons)
        specs.append({'profile': profile, 'rules': current, 'axes': axes, 'eventAxes': event_axes,
                      'eventCount': math.prod(len(values) for _, values in event_axes),
                      'ruleCount': math.prod(len(values) for _, values in axes)})
    return specs, unassessed


def _history(tournament):
    completed = tournament.get('completedRounds', 0)
    by_id = {str(p['id']): p for p in tournament.get('players', [])}
    records = {identifier: defaultdict(list) for identifier in by_id}
    for identifier, player in by_id.items():
        for record in player.get('results', []):
            if record['round'] <= completed:
                records[identifier][record['round']].append(record)
    expected = recorded = resolved = complete = known_opponents = known_colors = 0
    reasons, pending, seen = [], [], set()
    for identifier, player in by_id.items():
        for rnd in range(1, completed + 1):
            if not player.get('entryRound', 1) <= rnd <= player.get('withdrawnAfterRound', tournament['rounds']):
                continue
            expected += 1
            rows = records[identifier].get(rnd, [])
            if len(rows) != 1:
                reasons.append(f"{player['name']}, round {rnd}: " + ('missing history record' if not rows else 'duplicate history records'))
                continue
            recorded += 1
            record = rows[0]
            is_pending = record.get('result') == 'UNPLAYED'
            requires_game = is_pending or record.get('result') in PLAYED_RESULTS and record.get('played', True)
            opponent = str(record['opponentId']) if record.get('opponentId') is not None else None
            reverse_rows = records.get(opponent, {}).get(rnd, []) if opponent in records else []
            reverse = reverse_rows[0] if len(reverse_rows) == 1 else None
            reciprocal = bool(reverse and str(reverse.get('opponentId')) == identifier)
            known_game = bool(opponent in by_id and reciprocal and opponent != identifier)
            color = record.get('color')
            known_color = bool(color in {'W', 'B'} and reverse and reverse.get('color') in {'W', 'B'} and reverse['color'] != color)
            resolved += int(not is_pending)
            if requires_game:
                known_opponents += int(known_game)
                known_colors += int(known_color)
                if not known_game or not known_color:
                    reasons.append(f"{player['name']}, round {rnd}: " + ('opponent history is unknown or inconsistent' if not known_game else 'played colors are unknown or inconsistent'))
            if not is_pending and (not requires_game or known_game and known_color):
                complete += 1
            if is_pending and known_game and known_color:
                key = (rnd, *sorted((identifier, opponent)))
                if key in seen:
                    continue
                seen.add(key)
                if reverse.get('result') != 'UNPLAYED':
                    reasons.append(f"{player['name']}, round {rnd}: pending and recorded outcomes conflict")
                    continue
                white, black = (identifier, opponent) if color == 'W' else (opponent, identifier)
                pending.append({'round': rnd, 'whiteId': white, 'blackId': black})
    return {'expectedRecords': expected, 'recordedRecords': recorded, 'resolvedRecords': resolved,
            'completeRecords': complete, 'knownOpponentRecords': known_opponents, 'knownColorRecords': known_colors,
            'percent': _pct(Fraction(complete, expected)) if expected else 100,
            'pendingGames': len(pending), 'unmodellableRecords': len(reasons)}, pending, list(dict.fromkeys(reasons))


def _decode(index, axes):
    choices = []
    for _, values in reversed(axes):
        index, digit = divmod(index, len(values))
        choices.append(values[digit])
    return list(reversed(choices))


def _truncated(outcome):
    if outcome.get('blockingReason') == 'search-limit':
        return True
    messages = ' '.join(outcome.get('warnings', [])).casefold()
    if any(message in messages for message in ('reached its budget', 'search limit reached', 'exceeded its execution')):
        return True
    return any(_truncated(phase['forecast']) for phase in outcome.get('phaseForecasts', []))


def _assignments(candidate, outcome):
    assignments = {}
    def assign(identifier, opponent, color, kind):
        identifier = str(identifier)
        if identifier in assignments:
            raise ValueError('A returned candidate assigns a player more than once.')
        assignments[identifier] = (str(opponent) if opponent is not None else None, color, kind)
    for board in candidate.get('pairings', []):
        white, black = str(board['white']['id']), str(board['black']['id'])
        if white == black:
            raise ValueError('A returned candidate contains a self-pairing.')
        assign(white, black, 'W', 'game')
        assign(black, white, 'B', 'game')
    byes = candidate.get('byes')
    if byes is None:
        byes = [{'player': candidate['bye']}] if candidate.get('bye') else []
    for bye in byes:
        assign(bye['player']['id'], None, None, 'pairingBye')
    for bye in candidate.get('requestedByes', outcome.get('requestedByes', [])):
        assign(bye['player']['id'], None, None, 'requestedBye')
    return assignments


def _candidate_distribution(outcome):
    phases = outcome.get('phaseForecasts', [])
    if phases:
        distributions, complete, count = {}, {}, 1
        for phase in phases:
            distribution, exhaustive, pool_count = _candidate_distribution(phase['forecast'])
            if set(distributions) & set(distribution):
                raise ValueError('A player occurs in several pairing pools.')
            distributions.update(distribution)
            complete.update(exhaustive)
            count *= pool_count
        return distributions, complete, count
    candidates = outcome.get('candidates') or [outcome]
    objective = outcome.get('objective', candidates[0].get('objective'))
    candidates = [candidate for candidate in candidates if candidate.get('objective') == objective]
    if not candidates:
        raise ValueError('No returned candidate matches the selected procedure priority.')
    unique = {}
    for candidate in candidates:
        assignments = _assignments(candidate, outcome)
        unique[tuple(sorted(assignments.items()))] = assignments
    candidates = list(unique.values())
    identifiers = set(candidates[0])
    if any(set(candidate) != identifiers for candidate in candidates):
        raise ValueError('Returned alternatives disagree on participating-player coverage.')
    distributions = {identifier: Counter() for identifier in identifiers}
    for candidate in candidates:
        for identifier, assignment in candidate.items():
            distributions[identifier][assignment] += Fraction(1, len(candidates))
    complete = {identifier: outcome.get('stats', {}).get('exhaustive') is True for identifier in identifiers}
    return distributions, complete, len(candidates)


def _unmodelled_setup(tournament, settings, specs):
    tracking = tournament.get('tracking', {})
    if not tracking.get('enabled'):
        return []
    reasons = []
    knowledge = settings['ruleKnowledge']
    if tracking.get('profile', 'unknown') == 'unknown' and knowledge.get('profile') != 'known' and len(specs) == 1:
        reasons.append('The pairing procedure is unconfirmed; alternative procedures were not declared for analysis.')
    if not tracking.get('roundsKnown'):
        reasons.append('The event length is unconfirmed; alternative final-round boundaries were not enumerated.')
    if not tracking.get('startingOrderKnown'):
        reasons.append('The original starting order is unconfirmed; unknown lot-order permutations were not enumerated.')
    if tracking.get('schedulePolicy') == 'unknown' and len({p.get('schedule', '') for p in tournament.get('players', [])}) > 1:
        reasons.append('The schedule-pool policy is unconfirmed; unknown merges were not invented.')
    return reasons


def _focus_impact(player_id, target, pending, observations, specs, names, enabled, scope_complete):
    """Compare executions differing in exactly one unresolved outcome."""
    if not player_id:
        return None
    expected = (3 * sum(spec['ruleCount'] * spec['eventCount'] for spec in specs)
                * 3 ** (len(pending) - 1)) if pending and enabled else 0
    games = []
    for index, game in enumerate(pending):
        groups = defaultdict(dict)
        for observation in observations:
            outcomes = observation['results']
            if len(outcomes) != len(pending):
                continue
            context = (observation['context'], outcomes[:index] + outcomes[index + 1:])
            groups[context][outcomes[index]] = observation
        comparisons, opponent_changed, assignment_changed, alternatives_complete = 0, False, False, True
        for group in groups.values():
            rows = list(group.values())
            for offset, left in enumerate(rows):
                for right in rows[offset + 1:]:
                    comparisons += 1
                    alternatives_complete &= left['exhaustive'] and right['exhaustive']
                    opponents = []
                    for row in (left, right):
                        distribution = Counter()
                        for (opponent, _, _), support in row['assignments'].items():
                            distribution[opponent] += support
                        opponents.append(distribution)
                    opponent_changed |= opponents[0] != opponents[1]
                    assignment_changed |= left['assignments'] != right['assignments']
        complete = bool(expected and comparisons == expected and alternatives_complete and scope_complete)
        status = 'observed' if opponent_changed or assignment_changed else 'not-observed' if comparisons else 'untested'
        games.append({**game, 'whiteName': names.get(game['whiteId'], game['whiteId']),
            'blackName': names.get(game['blackId'], game['blackId']), 'status': status,
            'opponentMayChange': True if opponent_changed else False if complete else None,
            'assignmentMayChange': True if assignment_changed else False if complete else None,
            'comparisons': comparisons, 'declaredComparisons': _count(expected), 'complete': complete})
    return {'playerId': player_id, 'round': target, 'pendingGames': games,
        'note': ('Influence compares executions with the same rule and event settings and every other result fixed. '
                 'Observed changes describe returned opponent support or assignments. Unmatched, failed or incomplete '
                 'cases remain unknown; no observed change does not establish that a game is irrelevant outside the declared hypotheses.')}


def analyze_confidence(tournament, rules, base_forecast=None, *, settings=None, forecast_fn=None, clock=None):
    options = _settings(settings if settings is not None else tournament.get('forecastSettings'))
    with execution_budget(options['budgetMillis'] / 1000):
        return _analyze(tournament, rules, base_forecast, options, forecast_fn, clock)


def _analyze(tournament, rules, base_forecast, options, forecast_fn, clock):
    from .pairing import forecast, player_score
    if forecast_fn is None and tournament.get('tracking', {}).get('enabled'):
        from .follow import workspace_forecast
        forecast_fn = workspace_forecast
    clock, forecast_fn = clock or time.perf_counter, forecast_fn or forecast
    started = clock()
    event, rules = deepcopy(tournament), normalize_rules(rules)
    target = event['completedRounds'] + 1
    for player in event.get('players', []):
        player['results'] = [record for record in player.get('results', []) if record['round'] < target]
    data, pending, history_reasons = _history(event)
    data['unknownParticipation'] = len(event.get('_projectionParticipation', []))
    pending_ids = {game[key] for game in pending for key in ('whiteId', 'blackId')}
    score_gaps = [p for p in event.get('players', []) if p.get('sourceReportedScore', 0) > player_score(p, event.get('completedRounds', 0))]
    data['unreconciledPublishedScores'] = len(score_gaps)
    if any(p['id'] not in pending_ids for p in score_gaps):
        data['percent'] = None
    specs, selected_only_reasons = _profile_specs(event, rules, options)
    setup_reasons = _unmodelled_setup(event, options, specs) + selected_only_reasons
    reasons, assumptions = list(history_reasons) + setup_reasons, []
    if pending and options['includeMissingResults']:
        assumptions.append(f"Each of {len(pending)} unresolved known games is tested as a played White win, draw or Black win; these outcomes are equally weighted hypotheses, not game-result probabilities. Forfeits and absences are not inferred.")
    elif pending:
        reasons.append('Missing-results completion was disabled; unresolved results were not assigned outcomes.')
    if any(r.get('result') == 'ADJOURNED' for p in event.get('players', []) for r in p.get('results', [])):
        assumptions.append('Explicitly adjourned games retain their provisional half-point pairing score; they are not converted into unknown-result branches.')
    result_axes = [(f"result:{game['round']}:{game['whiteId']}", ['W', 'D', 'L']) for game in pending] if options['includeMissingResults'] else []
    results_count = 3 ** len(result_axes)
    for spec in specs:
        spec['axesAll'] = spec['axes'] + spec['eventAxes'] + result_axes
        spec['total'] = spec['ruleCount'] * spec['eventCount'] * results_count
    total = sum(spec['total'] for spec in specs)
    allocation = [0] * len(specs)
    remaining = min(total, options['maxScenarios'])
    while remaining:
        for index, spec in enumerate(specs):
            if allocation[index] < spec['total'] and remaining:
                allocation[index] += 1
                remaining -= 1
    names = {str(p['id']): p['name'] for p in event.get('players', [])}
    eligible = {str(p['id']) for p in event.get('players', []) if p.get('active', True)
                and p.get('entryRound', 1) <= target <= p.get('withdrawnAfterRound', event['rounds'])}
    selected_focus = str(event.get('tracking', {}).get('focusPlayerId') or '')
    focus_id = selected_focus if selected_focus in eligible else None
    focus_observations = []
    focus_targeted = bool(focus_id and result_axes)
    preferred = []
    if focus_targeted:
        # The first rule/event configuration uses the selected values. Reserve
        # controlled result contrasts there without increasing its allocation.
        all_draws = (results_count - 1) // 2
        preferred = [all_draws]
        order = sorted(range(len(pending)), key=lambda i: (focus_id not in
                       {pending[i]['whiteId'], pending[i]['blackId']}, i))
        for game_index in order:
            place = 3 ** (len(pending) - game_index - 1)
            preferred.extend((all_draws - place, all_draws + place))
    schedule = []
    for index, spec in enumerate(specs):
        size = allocation[index]
        spread = [0] if size == 1 else [(i * (spec['total'] - 1)) // (size - 1) for i in range(size)]
        indices, seen_indices = [], set()
        for scenario_index in preferred + (spread if size else []):
            if len(indices) >= size:
                break
            if scenario_index not in seen_indices:
                indices.append(scenario_index)
                seen_indices.add(scenario_index)
        schedule.append(indices)
    observed = {identifier: Counter() for identifier in eligible}
    assured = {identifier: Counter() for identifier in eligible}
    uncertain_mass = {identifier: Fraction(0) for identifier in eligible}
    evaluated_weight = usable_weight = Fraction(0)
    evaluated = usable = blocked = ties = limited = candidate_count = 0
    details, baseline = [], {}
    if base_forecast and base_forecast.get('status') == 'ok' and base_forecast.get('round') == target:
        try:
            baseline = _assignments(base_forecast, base_forecast)
        except (KeyError, TypeError, ValueError):
            pass
    if target > event['rounds']:
        reasons.append('All announced rounds are complete; there is no next-round assignment to assess.')
        schedule = [[] for _ in specs]
    budget_exhausted = False
    for offset in range(max(allocation, default=0)):
        if budget_exhausted:
            break
        for index, spec in enumerate(specs):
            if offset >= len(schedule[index]):
                continue
            if (clock() - started) * 1000 >= options['budgetMillis']:
                budget_exhausted = True
                break
            choices = _decode(schedule[index][offset], spec['axesAll'])
            scenario_rules, scenario_event = deepcopy(spec['rules']), deepcopy(event)
            rule_choices = {key: value for (key, _), value in zip(spec['axes'], choices)}
            scenario_rules.update(rule_choices)
            if scenario_event.get('tracking', {}).get('enabled') and scenario_event['tracking'].get('profile') == 'unknown':
                scenario_event['tracking']['assumedProfile'] = scenario_rules['profile']
            event_offset = len(spec['axes'])
            event_choices = {key: value for (key, _), value in zip(spec['eventAxes'], choices[event_offset:])}
            _apply_event_choices(scenario_event, event_choices)
            outcome_choices = choices[event_offset + len(spec['eventAxes']):]
            for game, code in zip(pending, outcome_choices):
                for player in scenario_event['players']:
                    if player['id'] not in {game['whiteId'], game['blackId']}:
                        continue
                    replacement = code if player['id'] == game['whiteId'] else {'W': 'L', 'D': 'D', 'L': 'W'}[code]
                    for record in player['results']:
                        if record['round'] == game['round']:
                            record['result'], record['played'] = replacement, True
                            record.pop('points', None)
            weight = Fraction(1, len(specs) * spec['total'])
            evaluated += 1
            evaluated_weight += weight
            description = {'profile': spec['profile'], 'rules': rule_choices, 'eventChoices': event_choices,
                           'results': [{**game, 'result': code} for game, code in zip(pending, outcome_choices)]}
            if event.get('_projectionParticipation'):
                description['participation'] = [{k: item[k] for k in ('playerId', 'name', 'round')}
                    | {'choice': event_choices[f"participation:{item['round']}:{item['playerId']}"]}
                    for item in event['_projectionParticipation']]
            try:
                if spec['profile'] not in SUPPORTED_PROFILES:
                    raise ValueError('This profile has no supported standard Swiss confidence engine.')
                outcome = forecast_fn(scenario_event, normalize_rules(scenario_rules))
                if outcome.get('status') != 'ok' or _truncated(outcome):
                    raise ValueError(' '.join(outcome.get('issues', [])) or 'The scenario did not finish a complete engine result.')
                distribution, exhaustive, alternatives = _candidate_distribution(outcome)
                scenario_eligible = {str(p['id']) for p in scenario_event['players'] if p.get('active', True)
                    and p.get('entryRound', 1) <= target <= p.get('withdrawnAfterRound', scenario_event['rounds'])}
                if set(distribution) != scenario_eligible:
                    raise ValueError('The scenario did not assign every eligible player exactly once.')
                for identifier in eligible - scenario_eligible:
                    distribution[identifier] = Counter({(None, None, 'unavailable'): Fraction(1)})
                    exhaustive[identifier] = True
            except (KeyError, TypeError, ValueError, OSError, TimeoutError) as exc:
                blocked += 1
                message = str(exc)[:700] or 'The scenario could not be assessed.'
                reasons.append(message)
                details.append({**description, 'status': 'unassessed', 'reason': message})
                continue
            usable += 1
            usable_weight += weight
            ties += int(alternatives > 1)
            limited += int(not all(exhaustive.values()))
            candidate_count += alternatives
            if focus_id:
                from .player_facts import player_facts
                fact_ids = {focus_id} | {opponent for (opponent, _, _), support in distribution[focus_id].items()
                                        if opponent is not None and support > 0}
                scenario_facts = {identifier: player_facts(scenario_event, identifier, target - 1) for identifier in fact_ids}
                focus_observations.append({'context': (index, tuple(choices[:event_offset + len(spec['eventAxes'])])),
                    'results': tuple(outcome_choices), 'assignments': dict(distribution[focus_id]),
                    'exhaustive': exhaustive[focus_id], 'description': deepcopy(description), 'weight': weight,
                    'profile': spec['profile'], 'rules': normalize_rules(scenario_rules),
                    'eventChoices': deepcopy(event_choices), 'playerFacts': scenario_facts})
            for identifier, support_map in distribution.items():
                for assignment, support in support_map.items():
                    observed[identifier][assignment] += weight * support
                    if exhaustive[identifier]:
                        assured[identifier][assignment] += weight * support
                if not exhaustive[identifier]:
                    uncertain_mass[identifier] += weight
            details.append({**description, 'status': 'assessed', 'equalPriorityCandidates': _count(alternatives),
                            'alternativesComplete': all(exhaustive.values())})
    unexplored_weight = 1 - evaluated_weight
    failed_weight = evaluated_weight - usable_weight
    if unexplored_weight:
        reasons.append('The declared scenario space was not fully evaluated within the scenario/time budget.')
    if limited:
        reasons.append('Some US candidate sets reached their quota; additional equal-priority alternatives were not ruled out.')
    unmodelled_setup = bool(setup_reasons or history_reasons)
    player_rows = []
    for identifier in sorted(eligible, key=lambda item: (names[item].casefold(), item)):
        assignments = observed[identifier]
        opponent_support, opponent_assured = Counter(), Counter()
        unavailable_support = sum(support for (_, _, kind), support in assignments.items() if kind == 'unavailable')
        for (opponent, _, kind), support in assignments.items():
            if kind != 'unavailable':
                opponent_support[opponent] += support
        for (opponent, _, kind), support in assured[identifier].items():
            if kind != 'unavailable':
                opponent_assured[opponent] += support
        unknown = Fraction(1) if unmodelled_setup else unexplored_weight + failed_weight + uncertain_mass[identifier]
        def row(support, proven):
            return {'supportWeight': float(support), 'assessedWeight': float(usable_weight), 'totalWeight': 1,
                    'stabilityPercent': _pct(support / usable_weight) if usable_weight else None,
                    'lowerPercent': 0 if unmodelled_setup else _pct(proven),
                    'upperPercent': 100 if unmodelled_setup else _pct(min(Fraction(1), proven + unknown))}
        opponents = [{'opponentId': opponent, 'name': names.get(opponent, 'Bye') if opponent is not None else 'Bye',
                      **row(support, opponent_assured[opponent])} for opponent, support in opponent_support.items()]
        opponents.sort(key=lambda item: (-item['supportWeight'], item['opponentId'] or ''))
        exact = [{'opponentId': opponent, 'color': color, 'kind': kind,
                  **row(support, assured[identifier][(opponent, color, kind)])}
                 for (opponent, color, kind), support in assignments.items()]
        exact.sort(key=lambda item: (-item['supportWeight'], item['opponentId'] or '', item['color'] or ''))
        reference = baseline.get(identifier)
        selected_opponent = next((item for item in opponents if reference and item['opponentId'] == reference[0]), None)
        selected_exact = next((item for item in exact if reference and (item['opponentId'], item['color'], item['kind']) == reference), None)
        if reference and usable_weight and selected_opponent is None:
            selected_opponent = row(Fraction(0), Fraction(0))
        if reference and usable_weight and selected_exact is None:
            selected_exact = row(Fraction(0), Fraction(0))
        chosen = selected_opponent if reference else (opponents[0] if opponents else None)
        player_rows.append({'playerId': identifier, 'name': names[identifier],
            'unavailableSupportPercent': _pct(unavailable_support / usable_weight) if usable_weight else None,
            'availabilitySupportPercent': _pct(1 - unavailable_support / usable_weight) if usable_weight else None,
            'reference': {'opponentId': reference[0], 'color': reference[1], 'kind': reference[2]} if reference else None,
            'modalOpponentId': opponents[0]['opponentId'] if opponents else None,
            'opponentStabilityPercent': opponents[0]['stabilityPercent'] if opponents else None,
            'assignmentStabilityPercent': exact[0]['stabilityPercent'] if exact else None,
            'selectedOpponentSupportPercent': selected_opponent['stabilityPercent'] if selected_opponent else None,
            'selectedAssignmentSupportPercent': selected_exact['stabilityPercent'] if selected_exact else None,
            'confidencePercent': chosen['lowerPercent'] if chosen and not unmodelled_setup else None,
            'opponents': opponents, 'assignments': exact})
    complete = evaluated == total and not blocked and not limited and not unmodelled_setup
    if focus_id:
        from .opponent_conditions import opponent_conditions
        routes = opponent_conditions(focus_id, focus_observations, pending, names, complete=complete)
        by_opponent = {item['opponentId']: item for item in routes['opponents']}
        for player_row in player_rows:
            if player_row['playerId'] != focus_id:
                continue
            for opponent in player_row['opponents']:
                condition = by_opponent.get(opponent['opponentId'])
                if condition:
                    opponent.update({key: condition[key] for key in ('observedCases', 'conditions', 'examplesTruncated')})
            player_row['conditionsNote'] = routes['note']
    status = 'quantified' if complete and usable else 'partial' if usable else 'unavailable'
    axes = [{'profile': spec['profile'], 'key': key, 'scope': 'rule', 'values': values} for spec in specs for key, values in spec['axes']]
    event_axes = [{'profile': spec['profile'], 'key': key, 'scope': 'event', 'values': values} for spec in specs for key, values in spec['eventAxes']]
    headline = ('Opponents stable across all declared scenarios' if status == 'quantified' and all(p['opponentStabilityPercent'] == 100 for p in player_rows)
                else 'Pairings vary across declared scenarios' if status == 'quantified'
                else 'Partial scenario assessment' if usable else 'Insufficient evidence for numerical pairing confidence')
    return {'version': 1, 'method': 'scenario-stability', 'calibratedProbability': False,
            'status': status, 'headline': headline, 'targetRound': target,
            'inputHash': _digest(tournament), 'rulesHash': _digest(rules),
            'generatedAt': datetime.now(timezone.utc).isoformat(),
            'scenarios': {'total': _count(total), 'evaluated': evaluated, 'usable': usable,
                'samplingMethod': 'focus-contrasts-then-spread' if focus_targeted else 'spread',
                'blocked': blocked, 'unassessed': _count(total - usable), 'totalWeight': 1,
                'evaluatedWeight': float(evaluated_weight), 'usableWeight': float(usable_weight),
                'unassessedWeight': float(1 - usable_weight), 'coveragePercent': _pct(evaluated_weight),
                'successfulCoveragePercent': _pct(usable_weight)},
            'dataCompleteness': data, 'players': player_rows, 'assumptions': assumptions,
            'focusImpact': _focus_impact(focus_id, target, pending, focus_observations, specs, names,
                                         options['includeMissingResults'], not unmodelled_setup),
            'unassessedReasons': list(dict.fromkeys(reasons)), 'alternativeCoverage': 'unassessed' if not usable else 'limited' if limited else 'complete',
            'factors': {'axes': axes + event_axes, 'events': {'uncertainSettings': len({axis['key'] for axis in event_axes}), 'configurations': _count(sum(spec['eventCount'] for spec in specs)), 'axes': event_axes}, 'rules': {'uncertainSettings': len({axis['key'] for axis in axes}),
                'configurations': _count(sum(spec['ruleCount'] for spec in specs)), 'profiles': [spec['profile'] for spec in specs], 'axes': axes},
                'missingResults': {'pendingGames': len(pending), 'outcomeCombinations': _count(results_count), 'unmodellableRecords': data['unmodellableRecords']},
                'alternatives': {'scenariosWithTies': ties, 'returnedCandidates': _count(candidate_count), 'limitedScenarios': limited}},
            'scenarioDetails': details,
            'scopeNotes': ['Percentages are conditional support across equally weighted declared hypotheses, not calibrated probabilities of the arbiter decision.',
                *(['Focus sampling first tests an all-draw completion and one-game White/Black-win variations under the selected rule/event configuration; remaining slots use spread sampling. This targeted subset is not a random or representative probability sample.'] if focus_targeted else []),
                'Each procedure receives equal total weight; its settings and played-result completions share that weight equally. Equal-priority returned candidates split each scenario weight.',
                'Support ranges retain unknown mass from failures, omitted scenarios and incomplete candidate sets. Unknown opponents, colors and event details are not invented.',
                'Unrecorded withdrawals, forfeits and assumptions outside the declared settings are not modelled. Explicit adjourned games retain their provisional half-point pairing score.',
                'US support covers the implemented procedural search. Dutch uses its prescribed deterministic result for each input, without enumerating different legal Dutch pairings.'],
            'elapsedMillis': round((clock() - started) * 1000)}





