"""Shared scenario mathematics, data boundaries and real US/Dutch integration."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from app.confidence import analyze_confidence
from app.dutch import availability
from app.pairing import DEFAULT_RULES, forecast, normalize_rules

CATALOG = [
    {'key': 'firstRoundColor', 'profiles': ['us-chess', 'fide-dutch'], 'scenarioEligible': True, 'typicalAlternatives': ['W', 'B']},
    {'key': 'usColorMethod', 'profiles': ['us-chess'], 'scenarioEligible': True, 'typicalAlternatives': ['look-ahead', 'top-down']},
    {'key': 'usTranspositionStyle', 'profiles': ['us-chess'], 'scenarioEligible': True, 'typicalAlternatives': ['shift', 'direct-swap']},
    {'key': 'usColorAlternationLimit', 'profiles': ['us-chess'], 'scenarioEligible': True, 'typicalAlternatives': [80]},
]


def event():
    return {'name': 'Independent Open', 'rounds': 4, 'completedRounds': 0,
            'players': [{'id': identifier, 'name': identifier.upper(), 'rating': 2000 - 100 * i,
                         'pairingNumber': i + 1, 'active': True, 'results': []}
                        for i, identifier in enumerate('abcd')]}


def options(**kwargs):
    return {'ruleKnowledge': {key: 'known' for key in DEFAULT_RULES}, 'ruleAlternatives': {},
            'includeMissingResults': True, 'maxScenarios': 48, 'budgetMillis': 1000, **kwargs}


def candidate(pairs, objective=None):
    return {'pairings': [{'board': i + 1, 'white': {'id': a}, 'black': {'id': b}} for i, (a, b) in enumerate(pairs)],
            'bye': None, 'objective': objective if objective is not None else [0]}


def outcome(pairs=(('a', 'b'), ('c', 'd')), candidates=None, exhaustive=True):
    first = candidate(pairs)
    return {'round': 1, 'status': 'ok', 'rules': normalize_rules(), 'pairings': first['pairings'],
            'bye': None, 'requestedByes': [], 'objective': [0], 'candidates': candidates or [first],
            'stats': {'exhaustive': exhaustive, 'candidateQuotaReached': not exhaustive}, 'warnings': []}


def player(result, identifier='a'):
    return next(p for p in result['players'] if p['playerId'] == identifier)


def pending_event():
    result = event()
    result['completedRounds'] = 1
    for identifier, opponent, color, code in (('a', 'b', 'W', 'UNPLAYED'), ('b', 'a', 'B', 'UNPLAYED'),
                                             ('c', 'd', 'W', 'W'), ('d', 'c', 'B', 'L')):
        p = next(p for p in result['players'] if p['id'] == identifier)
        p['results'] = [{'round': 1, 'opponentId': opponent, 'color': color, 'result': code,
                         'played': code != 'UNPLAYED'}]
    return result


class ConfidenceTests(unittest.TestCase):
    def setUp(self):
        self.catalog = patch('app.confidence._catalog_controls', return_value=CATALOG)
        self.catalog.start()
        self.addCleanup(self.catalog.stop)

    def test_fixed_inputs_have_separate_opponent_and_exact_assignment_support(self):
        result = analyze_confidence(event(), DEFAULT_RULES, outcome(), settings=options(), forecast_fn=lambda *args: outcome())
        self.assertEqual(result['status'], 'quantified')
        self.assertFalse(result['calibratedProbability'])
        self.assertEqual(result['scenarios']['usable'], 1)
        self.assertEqual(player(result)['confidencePercent'], 100)
        self.assertEqual(player(result)['selectedAssignmentSupportPercent'], 100)

    def test_unknown_initial_color_changes_color_support_without_changing_opponent(self):
        known = options()['ruleKnowledge']; known['firstRoundColor'] = 'assumed'
        def simulate(t, r):
            return outcome() if r['firstRoundColor'] == 'W' else outcome((('b', 'a'), ('d', 'c')))
        result = analyze_confidence(event(), DEFAULT_RULES, outcome(), settings=options(ruleKnowledge=known), forecast_fn=simulate)
        self.assertEqual(result['scenarios']['total'], 2)
        self.assertEqual(player(result)['opponentStabilityPercent'], 100)
        self.assertEqual(player(result)['assignmentStabilityPercent'], 50)
        self.assertEqual(player(result)['selectedAssignmentSupportPercent'], 50)

    def test_rule_hypotheses_change_opponents(self):
        known = options()['ruleKnowledge']; known['usColorMethod'] = 'assumed'
        def simulate(t, r):
            return outcome() if r['usColorMethod'] == 'look-ahead' else outcome((('a', 'c'), ('b', 'd')))
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options(ruleKnowledge=known), forecast_fn=simulate)
        self.assertEqual([row['stabilityPercent'] for row in player(result)['opponents']], [50, 50])
        self.assertEqual(result['factors']['rules']['uncertainSettings'], 1)

    def test_equally_good_candidates_split_weight_but_inferior_and_duplicate_candidates_do_not(self):
        first = candidate((('a', 'b'), ('c', 'd')))
        tie = candidate((('a', 'c'), ('b', 'd')))
        inferior = candidate((('a', 'd'), ('b', 'c')), [1])
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options(),
                    forecast_fn=lambda *args: outcome(candidates=[first, deepcopy(first), tie, inferior]))
        self.assertEqual(result['factors']['alternatives']['returnedCandidates'], 2)
        self.assertEqual([p['stabilityPercent'] for p in player(result)['opponents']], [50, 50])

    def test_profile_mass_is_equal_despite_different_numbers_of_relevant_settings(self):
        known = options()['ruleKnowledge']
        for key in ('profile', 'usColorMethod', 'usTranspositionStyle'):
            known[key] = 'assumed'
        def simulate(t, r):
            return outcome() if r['profile'] == 'us-chess' else outcome((('a', 'c'), ('b', 'd')))
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options(ruleKnowledge=known, ruleAlternatives={'profile': ['fide-dutch']}), forecast_fn=simulate)
        self.assertEqual(result['scenarios']['total'], 5)
        self.assertEqual(result['scenarios']['coveragePercent'], 100)
        self.assertEqual([p['stabilityPercent'] for p in player(result)['opponents']], [50, 50])

    def test_pending_known_game_has_three_reciprocal_played_scenarios_without_mutation(self):
        tournament, codes = pending_event(), []
        before = deepcopy(tournament)
        def simulate(t, r):
            a, b = t['players'][:2]
            code = a['results'][0]['result']
            self.assertEqual(b['results'][0]['result'], {'W': 'L', 'D': 'D', 'L': 'W'}[code])
            self.assertTrue(a['results'][0]['played'])
            codes.append(code)
            result = outcome((('a', 'c'), ('b', 'd'))) if code == 'W' else outcome((('a', 'd'), ('b', 'c')))
            result['round'] = 2
            return result
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options(), forecast_fn=simulate)
        self.assertEqual(codes, ['W', 'D', 'L'])
        self.assertEqual(result['scenarios']['total'], 3)
        self.assertEqual(result['dataCompleteness']['percent'], 50)
        self.assertEqual(player(result)['opponentStabilityPercent'], 66.67)
        self.assertEqual(tournament, before)
        self.assertIn('Forfeits and absences are not inferred', result['assumptions'][0])

    def test_future_records_never_advance_cutoff_or_enter_scenarios(self):
        tournament = event()
        for p in tournament['players']:
            p['results'] = [{'round': 1, 'opponentId': None, 'result': 'UNPLAYED', 'color': None}]
        def simulate(t, r):
            self.assertTrue(all(not p['results'] for p in t['players']))
            self.assertEqual(t['completedRounds'], 0)
            return outcome()
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options(), forecast_fn=simulate)
        self.assertEqual(result['targetRound'], 1)
        self.assertEqual(result['factors']['missingResults']['pendingGames'], 0)

    def test_failed_scenarios_retain_mass_and_widen_support_range(self):
        known = options()['ruleKnowledge']; known['firstRoundColor'] = 'assumed'
        def simulate(t, r):
            return outcome() if r['firstRoundColor'] == 'W' else {'status': 'blocked', 'issues': ['Unsupported input']}
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options(ruleKnowledge=known), forecast_fn=simulate)
        row = player(result)['opponents'][0]
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['scenarios']['blocked'], 1)
        self.assertEqual(result['scenarios']['successfulCoveragePercent'], 50)
        self.assertEqual((row['stabilityPercent'], row['lowerPercent'], row['upperPercent']), (100, 50, 100))

    def test_candidate_quota_does_not_become_exhaustive_confidence(self):
        tied = [candidate((('a', 'b'), ('c', 'd'))), candidate((('a', 'c'), ('b', 'd')))]
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options(), forecast_fn=lambda *args: outcome(candidates=tied, exhaustive=False))
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['alternativeCoverage'], 'limited')
        self.assertEqual(player(result)['opponents'][0]['lowerPercent'], 0)
        self.assertEqual(player(result)['opponents'][0]['upperPercent'], 100)

    def test_capped_analysis_spreads_samples_and_preserves_unexplored_mass(self):
        codes = []
        def simulate(t, r):
            codes.append(t['players'][0]['results'][0]['result'])
            return outcome()
        result = analyze_confidence(pending_event(), DEFAULT_RULES, settings=options(maxScenarios=2), forecast_fn=simulate)
        self.assertEqual(codes, ['W', 'L'])
        self.assertEqual(result['scenarios']['total'], 3)
        self.assertEqual(result['scenarios']['evaluated'], 2)
        self.assertEqual(result['scenarios']['coveragePercent'], 66.67)
        self.assertEqual(player(result)['opponents'][0]['lowerPercent'], 66.67)
        self.assertEqual(player(result)['opponents'][0]['upperPercent'], 100)

    def test_missing_colors_or_unknown_opponents_are_never_fabricated(self):
        tournament = pending_event()
        tournament['players'][0]['results'][0]['color'] = None
        before = deepcopy(tournament)
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options())
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['alternativeCoverage'], 'unassessed')
        self.assertEqual(result['scenarios']['usable'], 0)
        self.assertEqual(tournament, before)
        self.assertTrue(result['unassessedReasons'])
        self.assertIsNone(player(result)['confidencePercent'])

    def test_assumed_single_value_and_unknown_setup_do_not_claim_global_certainty(self):
        tournament = event()
        tournament['tracking'] = {'enabled': True, 'profile': 'us-chess', 'roundsKnown': False,
                                  'firstRoundColor': 'W', 'startingOrderKnown': False, 'acceleration': 'unknown'}
        known = options()['ruleKnowledge']; known['usColorAlternationLimit'] = 'assumed'
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options(ruleKnowledge=known), forecast_fn=lambda *args: outcome())
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(player(result)['opponentStabilityPercent'], 100)
        self.assertIsNone(player(result)['confidencePercent'])
        self.assertEqual(player(result)['opponents'][0]['lowerPercent'], 0)
        self.assertTrue(any('only its selected value' in reason for reason in result['unassessedReasons']))

    def test_reference_opponent_absent_from_scenarios_has_zero_support(self):
        result = analyze_confidence(event(), DEFAULT_RULES, outcome(), settings=options(),
                                    forecast_fn=lambda *args: outcome((('a', 'c'), ('b', 'd'))))
        row = player(result)
        self.assertEqual(row['reference']['opponentId'], 'b')
        self.assertEqual(row['modalOpponentId'], 'c')
        self.assertEqual(row['opponentStabilityPercent'], 100)
        self.assertEqual(row['selectedOpponentSupportPercent'], 0)
        self.assertEqual(row['selectedAssignmentSupportPercent'], 0)
        self.assertEqual(row['confidencePercent'], 0)

    def test_adjourned_games_retain_provisional_pairing_score(self):
        tournament = pending_event()
        for p in tournament['players'][:2]:
            p['results'][0].update(result='ADJOURNED', played=True)
        def simulate(t, r):
            self.assertEqual([p['results'][0]['result'] for p in t['players'][:2]], ['ADJOURNED', 'ADJOURNED'])
            return outcome()
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options(), forecast_fn=simulate)
        self.assertEqual(result['factors']['missingResults']['pendingGames'], 0)
        self.assertEqual(result['scenarios']['total'], 1)
        self.assertTrue(any('adjourned' in note for note in result['assumptions']))

    def test_separate_pool_alternatives_are_counted_in_their_own_marginals(self):
        tournament = event()
        for i, identifier in enumerate('efgh', 4):
            tournament['players'].append({'id': identifier, 'name': identifier.upper(), 'rating': 2000-i*100, 'results': []})
        first = outcome(candidates=[candidate((('a', 'b'), ('c', 'd'))), candidate((('a', 'c'), ('b', 'd')))])
        second = outcome((('e', 'f'), ('g', 'h')))
        combined = {'status': 'ok', 'stats': {'exhaustive': True}, 'phaseForecasts': [
            {'schedule': 'early', 'forecast': first}, {'schedule': 'late', 'forecast': second}]}
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options(), forecast_fn=lambda *args: combined)
        self.assertEqual(player(result, 'a')['opponentStabilityPercent'], 50)
        self.assertEqual(player(result, 'e')['opponentStabilityPercent'], 100)
        self.assertEqual(result['factors']['alternatives']['returnedCandidates'], 2)

    def test_time_budget_preserves_remaining_scenario_weight(self):
        known = options()['ruleKnowledge']; known['firstRoundColor'] = 'assumed'
        times = iter([0, 0, .2, .2])
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options(ruleKnowledge=known, budgetMillis=100),
                                    forecast_fn=lambda *args: outcome(), clock=lambda: next(times))
        self.assertEqual(result['scenarios']['evaluated'], 1)
        self.assertEqual(result['scenarios']['coveragePercent'], 50)
        self.assertEqual(result['status'], 'partial')

    def test_follow_published_totals_without_history_cannot_produce_fictitious_round_one_confidence(self):
        tournament = event()
        tournament['tracking'] = {'enabled': True, 'profile': 'us-chess', 'roundsKnown': True,
                                  'firstRoundColor': 'W', 'startingOrderKnown': True, 'acceleration': 'none',
                                  'schedulePolicy': 'single'}
        tournament['sourceSettings'] = {'schedulePolicy': 'single'}
        for p in tournament['players']:
            p['sourceReportedScore'] = 1
        result = analyze_confidence(tournament, {**DEFAULT_RULES, 'candidateCount': 5}, settings=options())
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['scenarios']['usable'], 0)
        self.assertIsNone(result['dataCompleteness']['percent'])
        self.assertEqual(result['dataCompleteness']['unreconciledPublishedScores'], 4)
        self.assertTrue(any('Published standings contain points beyond' in reason for reason in result['unassessedReasons']))
        self.assertTrue(all(p['confidencePercent'] is None for p in result['players']))

    def acceleration_event(self, value='unknown'):
        tournament = event()
        tournament['tracking'] = {'enabled': True, 'profile': 'fide-dutch', 'roundsKnown': True,
                                  'firstRoundColor': 'W', 'startingOrderKnown': True,
                                  'acceleration': value, 'schedulePolicy': 'single'}
        tournament['sourceSettings'] = {'schedulePolicy': 'single'}
        return tournament

    def test_unknown_native_acceleration_models_none_and_baku_without_changing_evidence(self):
        tournament = self.acceleration_event()
        original = deepcopy(tournament)
        observed = []
        def simulate(t, r):
            method = t.get('acceleration', 'none')
            observed.append(method)
            self.assertEqual(t['tracking']['acceleration'], method)
            return outcome() if method == 'none' else outcome((('a', 'c'), ('b', 'd')))
        result = analyze_confidence(tournament, {**DEFAULT_RULES, 'profile': 'fide-dutch'}, settings=options(), forecast_fn=simulate)
        self.assertEqual(result['status'], 'quantified', result['unassessedReasons'])
        self.assertEqual(observed, ['none', 'baku'])
        self.assertEqual(result['scenarios']['total'], 2)
        self.assertEqual(result['factors']['events']['uncertainSettings'], 1)
        self.assertEqual(result['factors']['events']['axes'][0]['scope'], 'event')
        self.assertEqual([detail['eventChoices']['acceleration'] for detail in result['scenarioDetails']], ['none', 'baku'])
        self.assertEqual(player(result)['opponentStabilityPercent'], 50)
        self.assertEqual(tournament, original)

    def test_confirmed_acceleration_stays_fixed_unless_explicitly_assumed(self):
        tournament = self.acceleration_event('none')
        rules = {**DEFAULT_RULES, 'profile': 'fide-dutch'}
        fixed = analyze_confidence(tournament, rules, settings=options(), forecast_fn=lambda *args: outcome())
        self.assertEqual(fixed['scenarios']['total'], 1)
        varying = analyze_confidence(tournament, rules, settings=options(eventKnowledge={'acceleration': 'assumed'}), forecast_fn=lambda *args: outcome())
        self.assertEqual(varying['scenarios']['total'], 2)
        tournament['acceleration'] = 'baku'
        tournament['tracking']['acceleration'] = 'unknown'
        known = analyze_confidence(tournament, rules, settings=options(eventKnowledge={'acceleration': 'known'}), forecast_fn=lambda *args: outcome())
        self.assertEqual(known['scenarios']['total'], 1)
        self.assertEqual(known['status'], 'quantified', known['unassessedReasons'])

    def test_unconfirmed_baku_hypothesis_still_compares_unaccelerated_choice(self):
        tournament = self.acceleration_event()
        tournament['acceleration'] = 'baku'
        result = analyze_confidence(tournament, {**DEFAULT_RULES, 'profile': 'fide-dutch'}, settings=options(), forecast_fn=lambda *args: outcome())
        self.assertEqual([d['eventChoices']['acceleration'] for d in result['scenarioDetails']], ['baku', 'none'])
        self.assertEqual(tournament['acceleration'], 'baku')
        self.assertEqual(tournament['tracking']['acceleration'], 'unknown')

    def test_unconfirmed_acceleration_without_rounds_or_original_numbers_stays_unassessed(self):
        rules = {**DEFAULT_RULES, 'profile': 'fide-dutch'}
        for missing in ('rounds', 'numbers'):
            tournament = self.acceleration_event()
            if missing == 'rounds':
                tournament['tracking']['roundsKnown'] = False
            else:
                tournament['players'][0].pop('pairingNumber')
            result = analyze_confidence(tournament, rules, settings=options(), forecast_fn=lambda *args: outcome())
            self.assertEqual(result['scenarios']['total'], 1)
            self.assertEqual(result['status'], 'partial')
            self.assertIsNone(player(result)['confidencePercent'])
            self.assertEqual(result['factors']['events']['uncertainSettings'], 0)
            self.assertTrue(any('Baku' in reason for reason in result['unassessedReasons']))

    def test_manual_virtual_points_are_retained_and_never_replaced_by_baku(self):
        tournament = self.acceleration_event()
        tournament['players'][0]['virtualPoints'] = [{'round': 1, 'points': 1}]
        original = deepcopy(tournament)
        def simulate(t, r):
            self.assertEqual(t['players'][0]['virtualPoints'], [{'round': 1, 'points': 1}])
            self.assertNotEqual(t.get('acceleration'), 'baku')
            return outcome()
        result = analyze_confidence(tournament, {**DEFAULT_RULES, 'profile': 'fide-dutch'},
                                    settings=options(eventAlternatives={'acceleration': ['none', 'baku']}), forecast_fn=simulate)
        self.assertEqual(result['scenarios']['total'], 1)
        self.assertEqual(result['status'], 'partial')
        self.assertTrue(any('manual virtual points' in reason for reason in result['unassessedReasons']))
        self.assertEqual(tournament, original)

    def test_custom_baku_overrides_are_not_silently_removed_by_standard_hypotheses(self):
        tournament = self.acceleration_event()
        tournament['acceleration'] = {'method': 'baku', 'customRounds': 2}
        original = deepcopy(tournament)
        result = analyze_confidence(tournament, {**DEFAULT_RULES, 'profile': 'fide-dutch'}, settings=options(), forecast_fn=lambda *args: outcome())
        self.assertEqual(result['scenarios']['total'], 1)
        self.assertEqual(result['status'], 'partial')
        self.assertTrue(any('Custom acceleration overrides' in reason for reason in result['unassessedReasons']))
        self.assertEqual(tournament, original)

    def test_us_unknown_acceleration_is_not_silently_treated_as_native_baku(self):
        tournament = self.acceleration_event()
        tournament['tracking']['profile'] = 'us-chess'
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options(), forecast_fn=lambda *args: outcome())
        self.assertEqual(result['scenarios']['total'], 1)
        self.assertEqual(result['status'], 'partial')
        self.assertIsNone(player(result)['confidencePercent'])
        self.assertTrue(any('Unknown US Chess acceleration' in reason for reason in result['unassessedReasons']))

    def test_acceleration_axis_preserves_equal_profile_mass(self):
        tournament = self.acceleration_event()
        tournament['tracking']['profile'] = 'unknown'
        known = options()['ruleKnowledge']; known['profile'] = 'assumed'
        def simulate(t, r):
            if r['profile'] == 'fide-dutch' and t.get('acceleration') == 'baku':
                return outcome((('a', 'c'), ('b', 'd')))
            return outcome()
        result = analyze_confidence(tournament, DEFAULT_RULES, settings=options(ruleKnowledge=known, ruleAlternatives={'profile': ['fide-dutch']}), forecast_fn=simulate)
        self.assertEqual(result['scenarios']['total'], 3)
        self.assertEqual([r['stabilityPercent'] for r in player(result)['opponents']], [75, 25])
        self.assertEqual(result['scenarios']['coveragePercent'], 100)

    def test_unsupported_event_choices_are_rejected(self):
        for settings in (options(eventAlternatives={'acceleration': ['manual']}), options(eventKnowledge={'rounds': 'assumed'})):
            with self.assertRaises(ValueError):
                analyze_confidence(event(), DEFAULT_RULES, settings=settings)

    @unittest.skipUnless(availability()['available'], 'Pinned native Dutch engine unavailable')
    def test_real_native_none_baku_uncertainty_uses_two_supported_event_inputs(self):
        tournament = self.acceleration_event()
        tournament['rounds'] = 5
        for i, identifier in enumerate('efgh', 4):
            tournament['players'].append({'id': identifier, 'name': identifier.upper(), 'rating': 2000-i*100,
                                         'pairingNumber': i+1, 'active': True, 'results': []})
        original = deepcopy(tournament)
        result = analyze_confidence(tournament, {**DEFAULT_RULES, 'profile': 'fide-dutch'}, settings=options(budgetMillis=5000))
        self.assertEqual(result['scenarios']['usable'], 2, result['unassessedReasons'])
        self.assertEqual(result['status'], 'quantified', result['unassessedReasons'])
        self.assertEqual({d['eventChoices']['acceleration'] for d in result['scenarioDetails']}, {'none', 'baku'})
        self.assertEqual(tournament, original)

    def test_actual_us_engine_fixed_inputs(self):
        result = analyze_confidence(event(), DEFAULT_RULES, settings=options())
        self.assertEqual(result['scenarios']['usable'], 1, result['unassessedReasons'])
        self.assertEqual(result['status'], 'quantified')
        self.assertEqual(player(result)['opponentStabilityPercent'], 100)

    @unittest.skipUnless(availability()['available'], 'Pinned native Dutch engine unavailable')
    def test_actual_native_dutch_fixed_inputs_and_pending_outcomes(self):
        rules = {**DEFAULT_RULES, 'profile': 'fide-dutch'}
        fixed = analyze_confidence(event(), rules, settings=options())
        self.assertEqual(fixed['status'], 'quantified', fixed['unassessedReasons'])
        pending = analyze_confidence(pending_event(), rules, settings=options(budgetMillis=5000))
        self.assertEqual(pending['scenarios']['usable'], 3, pending['unassessedReasons'])
        self.assertEqual(pending['targetRound'], 2)
        self.assertEqual(pending['dataCompleteness']['percent'], 50)


if __name__ == '__main__':
    unittest.main()



