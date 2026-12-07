"""Round progress distinguishes published assignments from reviewed completion."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.feeds import preview_feed
from app.pairing import DEFAULT_RULES
from app.projection import analyze_projection, recommended_target_round, round_summary
from app.server import Store


def event(completed=1, published=2, rounds=7):
    source = {'name': 'Published progress', 'section': 'Open', 'rounds': rounds,
              'completedRounds': completed, 'latestRound': published,
              'sourceSettings': {'schedulePolicy': 'single'}, 'players': [
                  {'id': identifier, 'name': identifier.upper(), 'rating': 2000 - index * 100,
                   'pairingNumber': index + 1, 'results': []} for index, identifier in enumerate('abcd')]}
    by_id = {p['id']: p for p in source['players']}
    rounds_ = [(('a', 'b'), ('c', 'd')), (('c', 'a'), ('d', 'b')), (('a', 'd'), ('b', 'c'))]
    for rnd in range(1, published + 1):
        for white, black in rounds_[(rnd - 1) % len(rounds_)]:
            code = 'D' if rnd <= completed else 'UNPLAYED'
            for identifier, opponent, color in ((white, black, 'W'), (black, white, 'B')):
                by_id[identifier]['results'].append({'round': rnd, 'opponentId': opponent,
                    'color': color, 'result': code, 'played': code != 'UNPLAYED'})
    return source


def simulated(tournament, rules):
    return {'round': tournament['completedRounds'] + 1, 'status': 'ok', 'rules': rules,
            'pairings': [{'white': {'id': 'a'}, 'black': {'id': 'b'}},
                         {'white': {'id': 'c'}, 'black': {'id': 'd'}}],
            'requestedByes': [], 'objective': [0], 'stats': {'exhaustive': True}, 'warnings': []}


class RoundSummaryTests(unittest.TestCase):
    def test_latest_records_select_next_forecast_without_promoting_completion(self):
        source = event(completed=1, published=3)
        self.assertEqual(round_summary(source), {'completedRounds': 1, 'latestPublishedRound': 3,
            'targetRound': 4, 'finalRoundPublished': False, 'sectionComplete': False})
        self.assertEqual(source['completedRounds'], 1)

    def test_only_counters_or_requested_future_byes_do_not_publish_another_round(self):
        source = event()
        source['latestRound'] = 7
        source['players'][0]['scheduledByes'] = [{'round': 7, 'points': .5}]
        self.assertEqual(round_summary(source)['latestPublishedRound'], 2)
        self.assertEqual(recommended_target_round(source), 3)

    def test_final_pairings_and_completed_section_have_no_next_forecast(self):
        playing = round_summary(event(completed=5, published=7))
        self.assertTrue(playing['finalRoundPublished'])
        self.assertFalse(playing['sectionComplete'])
        self.assertIsNone(playing['targetRound'])
        complete = round_summary(event(completed=7, published=7))
        self.assertTrue(complete['sectionComplete'])
        self.assertIsNone(complete['targetRound'])

    def test_final_publication_returns_a_precise_no_future_round_message(self):
        with self.assertRaisesRegex(ValueError, "final round's pairings are published"):
            analyze_projection(event(completed=5, published=7), DEFAULT_RULES)

    def test_lagging_completion_can_project_after_all_published_assignments(self):
        source = event(completed=1, published=3)
        before = deepcopy(source)
        settings = {'ruleKnowledge': {key: 'known' for key in DEFAULT_RULES},
                    'maxScenarios': 2, 'budgetMillis': 1000}
        with patch('app.pairing.forecast', side_effect=simulated):
            result = analyze_projection(source, DEFAULT_RULES, settings=settings)
        self.assertEqual(result['targetRound'], 4)
        self.assertEqual(result['projection']['actualCompletedRounds'], 1)
        self.assertEqual(result['projection']['analysisThroughRound'], 3)
        self.assertEqual(result['factors']['missingResults']['pendingGames'], 4)
        self.assertEqual(result['scenarios']['usable'], 2, result['unassessedReasons'])
        self.assertEqual(source, before)

    def test_earlier_missing_round_is_not_replaced_by_a_participation_hypothesis(self):
        source = event(completed=1, published=3)
        source['players'][0]['results'] = [r for r in source['players'][0]['results'] if r['round'] != 2]
        with self.assertRaisesRegex(ValueError, 'round 2 is missing'):
            analyze_projection(source, DEFAULT_RULES)

    def test_earlier_unknown_color_is_not_fabricated(self):
        source = event(completed=1, published=3)
        source['players'][0]['results'][1]['color'] = None
        with self.assertRaisesRegex(ValueError, 'assigned color'):
            analyze_projection(source, DEFAULT_RULES)

    def test_preview_exposes_round_transition_even_when_missing_history_needs_review(self):
        current, incoming = event(completed=5, published=5), event(completed=5, published=6)
        incoming['players'][0]['results'] = [r for r in incoming['players'][0]['results'] if r['round'] != 6]
        before = deepcopy(current)
        preview = preview_feed(current, incoming)
        self.assertEqual(preview['summary']['previousRoundSummary']['targetRound'], 6)
        self.assertEqual(preview['summary']['roundSummary']['targetRound'], 7)
        self.assertEqual(preview['summary']['roundSummary']['latestPublishedRound'], 6)
        self.assertEqual(preview['summary']['roundSummary']['completedRounds'], 5)
        self.assertFalse(preview['autoApplySafe'])
        self.assertTrue(preview['summary']['missingHistory'])
        self.assertEqual(current, before)

    def test_server_state_exposes_the_same_shared_summary_without_saving(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'isolated.json'
            store = Store(path)
            store.tournament = event(completed=5, published=6)
            state = store.state()
            self.assertEqual(state['roundSummary'], round_summary(store.tournament))
            self.assertEqual(state['roundSummary']['targetRound'], 7)
            self.assertFalse(path.exists())


if __name__ == '__main__':
    unittest.main()
