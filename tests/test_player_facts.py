"""Display facts use recorded points and distinguish due from assigned color."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.confidence import analyze_confidence
from app.pairing import DEFAULT_RULES, normalize_rules
from app.player_facts import player_facts, player_facts_map


def history(colors):
    return [{'round': index + 1, 'opponentId': f'other-{index}', 'result': 'D',
             'color': color, 'played': True} for index, color in enumerate(colors)]


def event(records=None, **player_extra):
    return {'name': 'Recorded facts', 'rounds': 7, 'completedRounds': 0,
            'players': [{'id': 'a', 'name': 'Ada', 'rating': 1800,
                         'results': records or [], **player_extra}]}


class PlayerFactTests(unittest.TestCase):
    def test_equalization_precedes_alternation(self):
        for colors, due, reason, balance in [('W', 'B', 'equalization', 1),
                ('B', 'W', 'equalization', -1), ('WWB', 'B', 'equalization', 1),
                ('WB', 'W', 'alternation', 0), ('BW', 'B', 'alternation', 0)]:
            with self.subTest(colors=colors):
                facts = player_facts(event(history(colors)), 'a')
                self.assertEqual((facts['dueColor'], facts['dueReason'], facts['colorBalance']), (due, reason, balance))
                self.assertEqual(facts['colorHistory'], colors)

    def test_known_partial_round_is_included_without_advancing_event(self):
        source = event([{'round': 1, 'result': 'W', 'opponentId': 'x', 'color': 'B', 'played': True},
                        {'round': 2, 'result': 'W', 'opponentId': 'y', 'color': 'W', 'played': True}])
        source['completedRounds'] = 1
        before = deepcopy(source)
        current = player_facts(source, 'a')
        earlier = player_facts(source, 'a', 1)
        self.assertEqual((current['points'], current['throughRound'], current['dueColor']), (2, 2, 'B'))
        self.assertEqual((earlier['points'], earlier['throughRound'], earlier['dueColor']), (1, 1, 'W'))
        self.assertEqual(source, before)

    def test_byes_forfeits_and_pending_assigned_colors_do_not_count_as_played(self):
        records = history('W') + [
            {'round': 2, 'result': 'FORFEIT_WIN', 'opponentId': 'x', 'color': None, 'assignedColor': 'B', 'played': False},
            {'round': 3, 'result': 'BYE', 'points': .5, 'opponentId': None, 'color': None, 'played': False},
            {'round': 4, 'result': 'UNPLAYED', 'opponentId': 'y', 'color': 'B', 'played': False}]
        facts = player_facts(event(records), 'a')
        self.assertEqual(facts['points'], 2)
        self.assertEqual(facts['colorHistory'], 'W')
        self.assertEqual((facts['dueColor'], facts['dueReason']), ('B', 'equalization'))
        self.assertEqual(facts['pendingRounds'], [4])
        self.assertTrue(facts['partial'])
        self.assertFalse(facts['pointsComplete'])

    def test_missing_or_unknown_played_colors_never_get_a_guessed_preference(self):
        missing = player_facts(event([{'round': 2, 'result': 'W', 'color': 'W', 'played': True}]), 'a')
        self.assertEqual(missing['points'], 1)
        self.assertEqual(missing['missingRounds'], [1])
        self.assertIsNone(missing['dueColor'])
        self.assertFalse(missing['pointsComplete'])
        unknown = player_facts(event([{'round': 1, 'result': 'W', 'color': None, 'played': True}]), 'a')
        self.assertEqual(unknown['unknownColorRounds'], [1])
        self.assertEqual(unknown['dueReason'], 'unknown')
        self.assertIsNone(unknown['colorBalance'])
        self.assertEqual(unknown['points'], 1)
        self.assertTrue(unknown['pointsComplete'])

    def test_duplicate_records_make_points_ambiguous_instead_of_double_counting(self):
        records = history('W')
        records.append({**records[0], 'result': 'W'})
        facts = player_facts(event(records), 'a')
        self.assertIsNone(facts['points'])
        self.assertEqual(facts['duplicateRounds'], [1])
        self.assertIsNone(facts['dueColor'])
        self.assertTrue(facts['unknown'])

    def test_adjournment_points_and_colors_are_explicitly_provisional(self):
        facts = player_facts(event([{'round': 1, 'result': 'ADJOURNED', 'color': 'B', 'played': True}]), 'a')
        self.assertEqual(facts['points'], .5)
        self.assertEqual(facts['dueColor'], 'W')
        self.assertEqual(facts['provisionalRounds'], [1])
        self.assertTrue(facts['provisional'])
        self.assertTrue(facts['partial'])
        self.assertFalse(facts['pointsComplete'])

    def test_future_requests_and_original_entry_colors_are_not_inherited(self):
        source = event([], initialScore=2, scheduledByes=[{'round': 7, 'points': .5}], reentryOf='original')
        facts = player_facts(source, 'a')
        self.assertEqual((facts['points'], facts['throughRound']), (2, 0))
        self.assertEqual(facts['dueReason'], 'none')
        self.assertIsNone(facts['dueColor'])

    def test_map_uses_one_current_horizon_and_respects_participation_boundaries(self):
        source = event(history('W'))
        source['latestRound'] = 3
        source['players'].append({'id': 'b', 'name': 'Ben', 'rating': 1700, 'entryRound': 3,
                                  'results': [{'round': 3, 'result': 'HBYE', 'color': None, 'played': False}]})
        source['players'][0]['withdrawnAfterRound'] = 1
        facts = player_facts_map(source)
        self.assertEqual({row['throughRound'] for row in facts.values()}, {3})
        self.assertEqual(facts['a']['missingRounds'], [])
        self.assertEqual(facts['b']['missingRounds'], [])
        self.assertEqual(facts['b']['points'], .5)
        self.assertEqual(facts['a'], player_facts(source, 'a'))

    def test_invalid_horizon_or_identity_is_rejected(self):
        source = event()
        for horizon in (True, -1, 8):
            with self.assertRaises(ValueError):
                player_facts(source, 'a', horizon)
        with self.assertRaises(ValueError):
            player_facts(source, 'missing')
        source['players'].append(deepcopy(source['players'][0]))
        with self.assertRaises(ValueError):
            player_facts_map(source)

    def test_scenario_routes_use_scenario_points_and_actual_assigned_colors(self):
        source = {'name': 'Scenario facts', 'rounds': 4, 'completedRounds': 1, 'latestRound': 3,
                  'tracking': {'focusPlayerId': 'a'}, 'players': []}
        for identifier, opponent, color, code in [('a', 'b', 'W', 'UNPLAYED'), ('b', 'a', 'B', 'UNPLAYED'),
                                                  ('c', 'd', 'W', 'W'), ('d', 'c', 'B', 'L')]:
            source['players'].append({'id': identifier, 'name': identifier.upper(), 'rating': 1800,
                'results': [{'round': 1, 'opponentId': opponent, 'color': color, 'result': code, 'played': code != 'UNPLAYED'},
                            {'round': 3, 'opponentId': None, 'color': None, 'result': 'BYE', 'played': False}]})

        def simulate(_, rules):
            return {'round': 2, 'status': 'ok', 'rules': rules, 'objective': [0], 'warnings': [],
                    'pairings': [{'white': {'id': 'a'}, 'black': {'id': 'c'}}, {'white': {'id': 'b'}, 'black': {'id': 'd'}}],
                    'stats': {'exhaustive': True}}

        options = {'ruleKnowledge': {key: 'known' for key in DEFAULT_RULES}, 'maxScenarios': 3, 'budgetMillis': 1000}
        with patch('app.confidence._catalog_controls', return_value=[]):
            result = analyze_confidence(source, normalize_rules(), settings=options, forecast_fn=simulate)
        focus = next(p for p in result['players'] if p['playerId'] == 'a')
        routes = focus['opponents'][0]['conditions']
        self.assertEqual({row['focusFacts']['points'] for row in routes}, {0, .5, 1})
        self.assertTrue(all(row['focusFacts']['throughRound'] == 1 for row in routes))
        self.assertTrue(all(row['opponentFacts']['points'] == 1 for row in routes))
        self.assertTrue(all(row['focusFacts']['dueColor'] == 'B' for row in routes))
        self.assertTrue(all(row['assignments'][0]['color'] == 'W' and row['assignments'][0]['opponentColor'] == 'B' for row in routes))


if __name__ == '__main__':
    unittest.main()
