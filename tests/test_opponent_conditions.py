from copy import deepcopy
from fractions import Fraction
import json
import unittest

from app.opponent_conditions import opponent_conditions


PENDING=[{'round':5,'whiteId':'b','blackId':'c'},{'round':5,'whiteId':'d','blackId':'e'}]
NAMES={key:key.upper() for key in 'abcde'}


def observed(codes=('D','W'), opponent='b', share=Fraction(1), **extra):
    return {'profile':'us-chess','rules':{'firstRoundColor':'W'},'eventChoices':{'participation:5:x':'withdrawn'},
        'results':codes,'assignments':{(opponent,'W','game'):share},'exhaustive':True,**extra}


class OpponentConditionTests(unittest.TestCase):
    def test_routes_are_full_witnesses_and_do_not_mutate_observations(self):
        source=[observed(),observed(('W','L'),opponent='d')];before=deepcopy(source)
        result=opponent_conditions('a',source,PENDING,NAMES)
        self.assertEqual(source,before)
        route=result['opponents'][0]['conditions'][0]
        self.assertEqual([row['result'] for row in route['results']],['D','W'])
        self.assertEqual(route['results'][0]['whiteName'],'B')
        self.assertEqual(route['eventChoices'],{'participation:5:x':'withdrawn'})
        self.assertNotIn('a',{row['whiteId'] for row in route['results']},'known focus result is not branched')
        json.dumps(result,allow_nan=False)

    def test_equal_priority_support_does_not_become_certainty(self):
        result=opponent_conditions('a',[observed(share=Fraction(1,2),exhaustive=False)],PENDING,NAMES)
        route=result['opponents'][0]['conditions'][0]
        self.assertEqual(route['assignmentSupport'],.5);self.assertFalse(route['alternativesComplete'])
        self.assertIn('not necessary or guaranteed',result['note'])

    def test_deduplicates_witnesses_and_bounds_examples(self):
        observations=[observed(codes) for codes in [('W','W'),('W','D'),('W','L'),('D','W')]]
        observations.append(deepcopy(observations[0]))
        result=opponent_conditions('a',observations,PENDING,NAMES)
        row=result['opponents'][0]
        self.assertEqual(row['observedCases'],4);self.assertEqual(len(row['conditions']),3);self.assertTrue(row['examplesTruncated'])

    def test_examples_preserve_distinct_participation_contexts(self):
        observations=[observed(codes) for codes in [('W','W'),('W','D'),('W','L')]]
        observations.append(observed(eventChoices={'participation:5:x':'half'}))
        row=opponent_conditions('a',observations,PENDING,NAMES,max_examples=2)['opponents'][0]
        self.assertEqual({r['eventChoices']['participation:5:x'] for r in row['conditions']},{'withdrawn','half'})

    def test_unavailable_assignment_is_not_a_bye(self):
        unavailable=observed(assignments={(None,None,'unavailable'):Fraction(1)})
        self.assertEqual(opponent_conditions('a',[unavailable],PENDING,NAMES)['opponents'],[])
        bye=observed(assignments={(None,None,'bye'):Fraction(1)})
        self.assertEqual(opponent_conditions('a',[bye],PENDING,NAMES)['opponents'][0]['name'],'Bye')

    def test_incomplete_or_invalid_outcome_witness_is_rejected(self):
        self.assertEqual(opponent_conditions('a',[observed(('W',)),observed(('W','FORFEIT_WIN'))],PENDING,NAMES)['opponents'],[])

    def test_no_pending_games_preserves_rule_conditions(self):
        result=opponent_conditions('a',[observed(())],[],NAMES,complete=True)
        self.assertTrue(result['complete']);self.assertEqual(result['opponents'][0]['conditions'][0]['results'],[])

    def test_no_focus_and_invalid_limits(self):
        self.assertIsNone(opponent_conditions(None,[],[],{}))
        for limit in (True,0,11,'3'):
            with self.subTest(limit=limit),self.assertRaises(ValueError):
                opponent_conditions('a',[],[],{},max_examples=limit)

    def test_points_due_and_actual_assignment_colors_are_preserved_for_both_players(self):
        facts = {'a': {'points': 3.5, 'dueColor': 'B'}, 'b': {'points': 3, 'dueColor': 'W'}}
        assignments = {('b', 'W', 'game'): Fraction(1, 3), ('b', 'B', 'game'): Fraction(2, 3)}
        source = observed(assignments=assignments, playerFacts=facts)
        before = deepcopy(source)
        result = opponent_conditions('a', [source], PENDING, NAMES)
        route = result['opponents'][0]['conditions'][0]
        self.assertEqual(route['focusFacts'], facts['a'])
        self.assertEqual(route['opponentFacts'], facts['b'])
        colors = {row['color']: row for row in route['assignments']}
        self.assertEqual(colors['W']['opponentColor'], 'B')
        self.assertEqual(colors['B']['opponentColor'], 'W')
        self.assertAlmostEqual(colors['W']['support'], 1 / 3)
        self.assertAlmostEqual(colors['B']['support'], 2 / 3)
        self.assertEqual(route['assignmentSupport'], 1)
        self.assertEqual(source, before)
        json.dumps(result, allow_nan=False)

    def test_legacy_missing_facts_are_not_replaced_by_zero_or_due_colors(self):
        result = opponent_conditions('a', [observed()], PENDING, NAMES)
        route = result['opponents'][0]['conditions'][0]
        self.assertNotIn('focusFacts', route)
        self.assertNotIn('opponentFacts', route)
        self.assertEqual(route['assignments'][0]['color'], 'W')

    def test_bye_has_no_opponent_facts_or_invented_opponent_color(self):
        source = observed(assignments={(None, None, 'pairingBye'): Fraction(1)},
                          playerFacts={'a': {'points': 3, 'dueColor': 'W'}})
        route = opponent_conditions('a', [source], PENDING, NAMES)['opponents'][0]['conditions'][0]
        self.assertIsNone(route['opponentFacts'])
        self.assertIsNone(route['assignments'][0]['color'])
        self.assertIsNone(route['assignments'][0]['opponentColor'])


if __name__=='__main__':unittest.main()
