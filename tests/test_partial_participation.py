"""Missing participation is an explicit conditional axis, never a saved fact."""
from copy import deepcopy
from collections import Counter
import unittest
from unittest.mock import patch

from app.pairing import DEFAULT_RULES
from app.projection import analyze_projection


def event():
    players = [{'id': name, 'name': name.upper(), 'rating': 2000 - index * 100,
                'pairingNumber': index + 1, 'active': True, 'results': []}
               for index, name in enumerate('abcde')]
    by_id = {p['id']: p for p in players}
    for white, black in (('a', 'b'), ('c', 'd')):
        for identifier, opponent, color, code in ((white, black, 'W', 'W'), (black, white, 'B', 'L')):
            by_id[identifier]['results'].append({'round': 1, 'opponentId': opponent, 'color': color,
                                                'result': code, 'played': True})
    for white, black in (('a', 'c'), ('b', 'd')):
        for identifier, opponent, color in ((white, black, 'W'), (black, white, 'B')):
            by_id[identifier]['results'].append({'round': 2, 'opponentId': opponent, 'color': color,
                                                'result': 'UNPLAYED', 'played': False})
    by_id['e']['results'] = [{'round': 1, 'opponentId': None, 'color': None, 'result': 'HBYE', 'played': False}]
    return {'name': 'Unassigned participant', 'rounds': 4, 'completedRounds': 1, 'latestRound': 2,
            'players': players, 'sourceSettings': {'schedulePolicy': 'single'},
            'tracking': {'enabled': True, 'profile': 'us-chess', 'roundsKnown': True,
                         'startingOrderKnown': True, 'firstRoundColor': 'W', 'acceleration': 'none',
                         'focusPlayerId': 'a', 'schedulePolicy': 'single'}}


def settings(**extra):
    return {'ruleKnowledge': {key: 'known' for key in DEFAULT_RULES}, 'includeMissingResults': True,
            'maxScenarios': 96, 'budgetMillis': 5000, **extra}


def simulated_forecast(tournament, rules):
    target = tournament['completedRounds'] + 1
    eligible = [p for p in tournament['players'] if p.get('active', True)
                and p.get('entryRound', 1) <= target <= p.get('withdrawnAfterRound', tournament['rounds'])]
    boards = [{'board': index // 2 + 1, 'white': {'id': eligible[index]['id']},
               'black': {'id': eligible[index + 1]['id']}}
              for index in range(0, len(eligible) - 1, 2)]
    return {'round': target, 'status': 'ok', 'rules': rules, 'pairings': boards,
            'byes': [{'player': {'id': eligible[-1]['id']}, 'points': 1}] if len(eligible) % 2 else [],
            'requestedByes': [], 'objective': [0], 'warnings': [], 'stats': {'exhaustive': True}}


class PartialParticipationTests(unittest.TestCase):
    def test_four_hypotheses_are_explicit_and_saved_records_stay_real(self):
        source = event()
        before = deepcopy(source)
        with patch('app.follow.workspace_forecast', side_effect=simulated_forecast):
            result = analyze_projection(source, DEFAULT_RULES, settings=settings())
        self.assertEqual(source, before)
        self.assertEqual(result['projection']['actualCompletedRounds'], 1)
        self.assertEqual(result['projection']['targetRound'], 3)
        unknown = result['projection']['unknownParticipation']
        self.assertEqual([(item['playerId'], item['round']) for item in unknown], [('e', 2)])
        self.assertEqual(unknown[0]['choices'], ['withdrawn', 'zero', 'half', 'full'])
        self.assertEqual(result['scenarios']['total'], 36)
        self.assertEqual(result['scenarios']['usable'], 36, result['unassessedReasons'])
        counts = Counter(row['eventChoices']['participation:2:e'] for row in result['scenarioDetails'])
        self.assertEqual(counts, Counter({'withdrawn': 9, 'zero': 9, 'half': 9, 'full': 9}))
        self.assertTrue(all(row['participation'][0]['playerId'] == 'e' for row in result['scenarioDetails']))
        self.assertTrue(any('hypotheses' in note and 'unknown played encounters' in note for note in result['assumptions']))

    def test_withdrawal_is_unavailable_mass_not_an_invented_bye(self):
        with patch('app.follow.workspace_forecast', side_effect=simulated_forecast):
            result = analyze_projection(event(), DEFAULT_RULES, settings=settings())
        missing = next(p for p in result['players'] if p['playerId'] == 'e')
        focus = next(p for p in result['players'] if p['playerId'] == 'a')
        self.assertEqual(missing['unavailableSupportPercent'], 25)
        self.assertEqual(missing['availabilitySupportPercent'], 75)
        self.assertEqual(sum(row['stabilityPercent'] for row in missing['opponents']), 75)
        unavailable = [row for row in missing['assignments'] if row['kind'] == 'unavailable']
        self.assertEqual(len(unavailable), 1)
        self.assertEqual(unavailable[0]['stabilityPercent'], 25)
        self.assertEqual(focus['unavailableSupportPercent'], 0)
        self.assertEqual(focus['availabilitySupportPercent'], 100)

    def test_unfinished_round_totals_do_not_eliminate_hypothetical_losses(self):
        source = event()
        source['players'][0].update(sourceReportedScore=2, sourceReportedRound=2)
        seen = []

        def inspect(tournament, rules):
            self.assertNotIn('sourceReportedScore', tournament['players'][0])
            seen.append(tournament['players'][0]['results'][-1]['result'])
            return simulated_forecast(tournament, rules)

        with patch('app.follow.workspace_forecast', side_effect=inspect):
            result = analyze_projection(source, DEFAULT_RULES, settings=settings())
        self.assertEqual(result['scenarios']['usable'], 36)
        self.assertEqual(set(seen), {'W', 'D', 'L'})
        self.assertEqual(source['players'][0]['sourceReportedScore'], 2)

    def test_conditional_axis_stays_inside_existing_scenario_budget(self):
        with patch('app.follow.workspace_forecast', side_effect=simulated_forecast) as execute:
            result = analyze_projection(event(), DEFAULT_RULES, settings=settings(maxScenarios=7))
        self.assertEqual(execute.call_count, 7)
        self.assertEqual(result['scenarios']['evaluated'], 7)
        self.assertEqual(result['scenarios']['total'], 36)
        self.assertLess(result['scenarios']['coveragePercent'], 100)

    def test_multiple_missing_players_remain_an_explicit_structural_blocker(self):
        source = event()
        source['players'][2]['results'] = [r for r in source['players'][2]['results'] if r['round'] != 2]
        with self.assertRaisesRegex(ValueError, 'More than one player'):
            analyze_projection(source, DEFAULT_RULES, settings=settings())

    def test_unknown_colors_and_earlier_missing_history_are_not_fabricated(self):
        source = event()
        source['players'][0]['results'][-1]['color'] = None
        with self.assertRaisesRegex(ValueError, 'assigned color'):
            analyze_projection(source, DEFAULT_RULES, settings=settings())
        source = event()
        source['players'][-1]['results'] = []
        with self.assertRaisesRegex(ValueError, 'round 1 is missing'):
            analyze_projection(source, DEFAULT_RULES, settings=settings())

    def test_declared_unavailability_is_applied_only_to_the_temporary_copy(self):
        observed = {}

        def inspect(tournament, rules):
            missing = tournament['players'][-1]
            if missing.get('withdrawnAfterRound') == 1:
                observed['withdrawn'] = not any(r['round'] == 2 for r in missing['results'])
            else:
                code = next(r['result'] for r in missing['results'] if r['round'] == 2)
                observed[code] = True
            return simulated_forecast(tournament, rules)

        source = event()
        with patch('app.follow.workspace_forecast', side_effect=inspect):
            analyze_projection(source, DEFAULT_RULES, settings=settings())
        self.assertEqual(observed, {'withdrawn': True, 'ZERO': True, 'HBYE': True, 'BYE': True})
        self.assertNotIn('withdrawnAfterRound', source['players'][-1])
        self.assertNotIn('_projectionParticipation', source)
        self.assertEqual(len(source['players'][-1]['results']), 1)


if __name__ == '__main__':
    unittest.main()
