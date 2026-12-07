"""Pending-game influence requires controlled, focus-specific contrasts."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from app.confidence import analyze_confidence
from app.pairing import DEFAULT_RULES, forecast, normalize_rules


def event(two_pending=True):
    players = [{'id': identifier, 'name': identifier.upper(), 'rating': 2000 - index * 100,
                'active': True, 'results': []} for index, identifier in enumerate('abcd')]
    for identifier, opponent, color, code in (
        ('a', 'b', 'W', 'UNPLAYED'), ('b', 'a', 'B', 'UNPLAYED'),
        ('c', 'd', 'W', 'UNPLAYED' if two_pending else 'W'),
        ('d', 'c', 'B', 'UNPLAYED' if two_pending else 'L'),
    ):
        player = next(p for p in players if p['id'] == identifier)
        player['results'] = [{'round': 1, 'opponentId': opponent, 'color': color,
                              'result': code, 'played': code != 'UNPLAYED'}]
    return {'name': 'Controlled result effects', 'rounds': 4, 'completedRounds': 1,
            'players': players, 'tracking': {'focusPlayerId': 'a'}}


def options(**overrides):
    return {'ruleKnowledge': {key: 'known' for key in DEFAULT_RULES},
            'includeMissingResults': True, 'maxScenarios': 96, 'budgetMillis': 1000, **overrides}


def outcome(pairs=(('a', 'b'), ('c', 'd')), exhaustive=True):
    boards = [{'board': index + 1, 'white': {'id': white}, 'black': {'id': black}}
              for index, (white, black) in enumerate(pairs)]
    return {'round': 2, 'status': 'ok', 'rules': normalize_rules(), 'pairings': boards,
            'requestedByes': [], 'objective': [0], 'warnings': [],
            'stats': {'exhaustive': exhaustive, 'candidateQuotaReached': not exhaustive}}


def influence(result, white):
    return next(game for game in result['focusImpact']['pendingGames'] if game['whiteId'] == white)


class FocusImpactTests(unittest.TestCase):
    def setUp(self):
        catalog = patch('app.confidence._catalog_controls', return_value=[{
            'key': 'firstRoundColor', 'profiles': ['us-chess'],
            'scenarioEligible': True, 'typicalAlternatives': ['W', 'B']}])
        catalog.start()
        self.addCleanup(catalog.stop)

    def test_remote_result_effect_is_observed_with_other_results_fixed(self):
        source = event()
        before = deepcopy(source)

        def simulate(tournament, _):
            code = tournament['players'][2]['results'][0]['result']
            return outcome() if code == 'W' else outcome((('a', 'c'), ('b', 'd')))

        result = analyze_confidence(source, DEFAULT_RULES, settings=options(), forecast_fn=simulate)
        remote, own = influence(result, 'c'), influence(result, 'a')
        self.assertEqual(result['focusImpact']['playerId'], 'a')
        self.assertEqual(result['focusImpact']['round'], 2)
        self.assertEqual(remote['status'], 'observed')
        self.assertTrue(remote['opponentMayChange'])
        self.assertTrue(remote['complete'])
        self.assertEqual(remote['comparisons'], 9)
        self.assertEqual(own['status'], 'not-observed')
        self.assertFalse(own['opponentMayChange'])
        self.assertEqual(source, before)

    def test_rule_variation_cannot_be_misattributed_to_pending_result(self):
        known = options()['ruleKnowledge']
        known['firstRoundColor'] = 'assumed'

        def simulate(_, rules):
            return outcome() if rules['firstRoundColor'] == 'W' else outcome((('a', 'c'), ('b', 'd')))

        result = analyze_confidence(event(False), DEFAULT_RULES,
            settings=options(ruleKnowledge=known), forecast_fn=simulate)
        row = influence(result, 'a')
        self.assertEqual(row['status'], 'not-observed')
        self.assertEqual(row['comparisons'], 6)
        self.assertTrue(row['complete'])
        self.assertFalse(row['opponentMayChange'])
        self.assertEqual(next(p for p in result['players'] if p['playerId'] == 'a')['opponentStabilityPercent'], 50)

    def test_tiny_budget_prioritizes_focus_board_and_leaves_remote_game_untested(self):
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options(maxScenarios=2),
            forecast_fn=lambda t, _: outcome() if t['players'][0]['results'][0]['result'] == 'W'
            else outcome((('a', 'c'), ('b', 'd'))))
        own, remote = influence(result, 'a'), influence(result, 'c')
        self.assertEqual(result['scenarios']['evaluated'], 2)
        self.assertEqual(own['comparisons'], 1)
        self.assertEqual(own['status'], 'observed')
        self.assertFalse(own['complete'])
        self.assertEqual(remote['status'], 'untested')
        self.assertEqual(remote['comparisons'], 0)
        self.assertIsNone(remote['opponentMayChange'])
        self.assertFalse(remote['complete'])

    def test_unselected_focus_keeps_original_spread_sampling(self):
        source = event()
        source['tracking'].pop('focusPlayerId')
        result = analyze_confidence(source, DEFAULT_RULES, settings=options(maxScenarios=2),
                                    forecast_fn=lambda *_: outcome())
        choices = [tuple(game['result'] for game in row['results']) for row in result['scenarioDetails']]
        self.assertEqual(choices, [('W', 'W'), ('L', 'L')])
        self.assertEqual(result['scenarios']['samplingMethod'], 'spread')

    def test_six_pending_games_get_controlled_real_engine_tests_in_thirteen_calls(self):
        source = {'name': 'Six pending boards', 'rounds': 5, 'completedRounds': 1,
                  'tracking': {'focusPlayerId': 'p0'}, 'players': []}
        for index in range(12):
            source['players'].append({'id': f'p{index}', 'name': f'Player {index:02}',
                'rating': 2200 - index * 20, 'pairingNumber': index + 1, 'active': True,
                'results': [{'round': 1, 'opponentId': f'p{index ^ 1}',
                             'color': 'W' if index % 2 == 0 else 'B',
                             'result': 'UNPLAYED', 'played': False}]})
        before, calls = deepcopy(source), []

        def simulate(tournament, rules):
            calls.append(tuple(p['results'][0]['result'] for p in tournament['players'][::2]))
            return forecast(tournament, rules)

        rules = normalize_rules({'candidateCount': 1, 'searchMillis': 1000})
        result = analyze_confidence(source, rules,
            settings=options(maxScenarios=13, budgetMillis=5000), forecast_fn=simulate)
        self.assertEqual(len(calls), 13)
        self.assertEqual(result['scenarios']['evaluated'], 13)
        self.assertEqual(result['scenarios']['usable'], 13, result['unassessedReasons'])
        self.assertEqual(result['scenarios']['total'], 729)
        self.assertEqual(calls[0], ('D',) * 6)
        self.assertTrue(all(sum(code != 'D' for code in row) == 1 for row in calls[1:]))
        self.assertEqual(result['scenarios']['samplingMethod'], 'focus-contrasts-then-spread')
        for row in result['focusImpact']['pendingGames']:
            self.assertEqual(row['comparisons'], 3)
            self.assertNotEqual(row['status'], 'untested')
            self.assertFalse(row['complete'])
        self.assertTrue(any('not a random or representative' in note for note in result['scopeNotes']))
        self.assertEqual(source, before)

    def test_known_result_is_removed_from_pending_influence(self):
        result = analyze_confidence(event(False), DEFAULT_RULES, settings=options(), forecast_fn=lambda *_: outcome())
        self.assertEqual([row['whiteId'] for row in result['focusImpact']['pendingGames']], ['a'])
        self.assertEqual(influence(result, 'a')['comparisons'], 3)

    def test_color_only_change_is_distinguished_from_opponent_change(self):
        result = analyze_confidence(event(False), DEFAULT_RULES, settings=options(),
            forecast_fn=lambda t, _: outcome() if t['players'][0]['results'][0]['result'] == 'W'
            else outcome((('b', 'a'), ('c', 'd'))))
        row = influence(result, 'a')
        self.assertEqual(row['status'], 'observed')
        self.assertFalse(row['opponentMayChange'])
        self.assertTrue(row['assignmentMayChange'])

    def test_failed_contrast_does_not_claim_no_possible_effect(self):
        def simulate(tournament, _):
            if tournament['players'][0]['results'][0]['result'] == 'D':
                return {'status': 'blocked', 'issues': ['Unassessed fixture']}
            return outcome()

        result = analyze_confidence(event(False), DEFAULT_RULES, settings=options(), forecast_fn=simulate)
        row = influence(result, 'a')
        self.assertEqual(row['comparisons'], 1)
        self.assertFalse(row['complete'])
        self.assertEqual(row['status'], 'not-observed')
        self.assertIsNone(row['opponentMayChange'])

    def test_incomplete_candidates_preserve_uncertainty(self):
        result = analyze_confidence(event(False), DEFAULT_RULES, settings=options(),
            forecast_fn=lambda *_: outcome(exhaustive=False))
        row = influence(result, 'a')
        self.assertEqual(row['comparisons'], 3)
        self.assertFalse(row['complete'])
        self.assertIsNone(row['opponentMayChange'])

    def test_disabled_results_or_unselected_focus_are_not_assessed(self):
        source = event(False)
        result = analyze_confidence(source, DEFAULT_RULES, settings=options(includeMissingResults=False),
                                    forecast_fn=lambda *_: outcome())
        self.assertEqual(influence(result, 'a')['status'], 'untested')
        self.assertIsNone(influence(result, 'a')['opponentMayChange'])
        source['tracking'].pop('focusPlayerId')
        result = analyze_confidence(source, DEFAULT_RULES, settings=options(), forecast_fn=lambda *_: outcome())
        self.assertIsNone(result['focusImpact'])


if __name__ == '__main__':
    unittest.main()
