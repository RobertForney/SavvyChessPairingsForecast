"""Recorded/scenario points and played-color preference at an explicit horizon."""
from collections import defaultdict

from .pairing import PLAYED_RESULTS, POINTS, player_score
from .validation import integer


def _horizon(tournament, through_round):
    if through_round is None:
        through_round = max(tournament.get('completedRounds', 0), tournament.get('latestRound', 0),
                            max((r['round'] for p in tournament['players'] for r in p.get('results', [])), default=0))
    return integer(through_round, 'Player-facts round', 0, tournament['rounds'])


def player_facts(tournament, player_id, through_round=None):
    """Due color is a history preference, never a promised board assignment.

    The default includes known partial-round results. Scenario callers must pass
    their pairing horizon so later published records cannot leak into a route.
    """
    identifier = str(player_id)
    matches = [p for p in tournament['players'] if str(p['id']) == identifier]
    if len(matches) != 1:
        raise ValueError('Select one player in this tournament to inspect points and colors.')
    return _facts(tournament, matches[0], _horizon(tournament, through_round))


def player_facts_map(tournament, through_round=None):
    """Compute the global horizon and player identity lookup only once."""
    horizon = _horizon(tournament, through_round)
    by_id = {str(player['id']): player for player in tournament['players']}
    if len(by_id) != len(tournament['players']):
        raise ValueError('Player facts require unique player identities.')
    return {identifier: _facts(tournament, player, horizon) for identifier, player in by_id.items()}


def _facts(tournament, player, horizon):
    identifier = str(player['id'])
    rows = defaultdict(list)
    for record in player.get('results', []):
        if record['round'] <= horizon:
            rows[record['round']].append(record)
    duplicates = sorted(rnd for rnd, records in rows.items() if len(records) != 1)
    expected = range(player.get('entryRound', 1), min(horizon, player.get('withdrawnAfterRound', tournament['rounds'])) + 1)
    missing = [rnd for rnd in expected if rnd not in rows]
    pending, unknown_colors, colors = [], [], []
    invalid_result, provisional_rounds = False, []
    for rnd, records in sorted(rows.items()):
        if len(records) != 1:
            continue
        record = records[0]
        code = record.get('result')
        invalid_result |= code not in POINTS
        if code == 'ADJOURNED':
            provisional_rounds.append(rnd)
        if code == 'UNPLAYED':
            pending.append(rnd)
        if code in PLAYED_RESULTS and record.get('played', True):
            if record.get('color') in {'W', 'B'}:
                colors.append(record['color'])
            else:
                unknown_colors.append(rnd)
    provisional = bool(provisional_rounds)
    unknown = bool(missing or unknown_colors or duplicates or invalid_result)
    balance = colors.count('W') - colors.count('B')
    if unknown:
        due, reason = None, 'unknown'
    elif balance:
        due, reason = ('B' if balance > 0 else 'W'), 'equalization'
    elif colors:
        due, reason = ('B' if colors[-1] == 'W' else 'W'), 'alternation'
    else:
        due, reason = None, 'none'
    points = None if duplicates or invalid_result else player_score(player, horizon)
    return {'playerId': identifier, 'name': player['name'], 'throughRound': horizon,
        'points': points, 'pointsComplete': not bool(pending or missing or duplicates or invalid_result or provisional),
        'dueColor': due, 'dueReason': reason, 'colorBalance': None if unknown else balance,
        'colorHistory': ''.join(colors), 'pending': bool(pending), 'missing': bool(missing),
        'unknown': unknown, 'partial': bool(pending or unknown or provisional), 'provisional': provisional,
        'provisionalRounds': provisional_rounds,
        'pendingRounds': pending, 'missingRounds': missing, 'unknownColorRounds': unknown_colors,
        'duplicateRounds': duplicates}
