import unittest
from collections import Counter
from copy import deepcopy

import judge
import strategy


class StrategyTest(unittest.TestCase):
    def setUp(self):
        info = {'Island': {}, 'Body': {'type':'Creature','manaCost':'{1}{U}'},
                'Spell': {'type':'Instant','manaCost':'{U}'}}
        self.state = judge.evidence(Counter(Island=17, Body=23),
                                    Counter(Island=17, Body=10, Spell=13), info, 42, 50)
        self.plans = {}
        for k, metric in zip('AB', ('t2_body_then_t3_body', 't2_body_then_t3_noncreature')):
            self.plans[k] = dict(type='tempo',plan='attack',cards=['Body'],limit='no combat',
                                 primary=[dict(id='t2_body',why='early'),dict(id=metric,why='follow')],
                                 risk=dict(id='t2_body_then_t3_noncreature' if k=='A' else 't2_body_then_t3_body',why='alternative'))

    @staticmethod
    def answer(data, winner):
        keys = ('plan_A plan_B key_difference fast_opponent stalled_board '
                'removal_heavy counterargument uncertainty').split()
        return dict(dict.fromkeys(keys, 'example'), winner=winner, cards=['Body'],
                    assessments={k:dict.fromkeys(data[k]['metrics'],'impact') for k in 'AB'})

    def test_separate_then_compare(self):
        calls = []
        def ask(system, data):
            calls.append(data)
            if len(calls) <= 2:
                self.assertEqual(system, strategy.BASIC_CLASSIFY)
                self.assertNotIn('play', data['deck'])
                self.assertNotIn('axes', data)
                self.assertNotIn('alsa', data['catalog'])
                return self.plans['AB'[len(calls)-1]]
            self.assertNotIn('play', data['A'])
            self.assertNotIn('t5_five_lands', data['B']['metrics'])
            return self.answer(data, 'A' if len(calls)==3 else 'B')
        result = judge.staged_review(self.state, ask)
        self.assertEqual(result['verdict'], 'A')
        self.assertEqual(len(calls), 4)
        self.assertNotIn('Spell', calls[0]['cards'])
        self.assertEqual(calls[2]['A'], calls[3]['B'])
        self.assertEqual(calls[2]['B'], calls[3]['A'])
        self.assertNotIn('scores', result)
        self.assertIn('play', result['profiles']['A']['metrics']['t2_body']['relative']['TRK全体'])

    def test_no_numeric_plan_needed_for_normal_comparison(self):
        for k in 'AB':
            self.state[k]['axes'] = dict.fromkeys(strategy.AXES, 50)
            self.plans[k]['primary'][0]['id'] = 'defense'
        setup = judge.staged_review(self.state)
        self.assertNotIn('evidence', setup)
        self.assertNotIn('weights', setup['classification_system'])
        data = judge.staged_review(self.state, plans=self.plans)
        self.assertNotIn('scores', data)
        for order in ('original','swapped'):
            for k in 'AB':
                side = data[order][k]
                self.assertNotIn('type_score', side)
                self.assertNotIn('shared_delta', side)
                self.assertEqual(side['metrics']['defense']['relative']['TRK全体']['both'],'平均付近')

    def test_invalid_plan(self):
        for key in ('t2_body','alsa','attack_small','missing','t4_four_lands'):
            plans = deepcopy(self.plans)
            plans['A']['risk']['id'] = key
            with self.assertRaises(ValueError):
                judge.staged_review(self.state, plans=plans)
        self.plans['A']['cards'] = ['Spell']
        with self.assertRaises(ValueError):
            judge.staged_review(self.state, plans=self.plans)

    def test_offline(self):
        inputs = judge.staged_review(self.state, plans=self.plans)
        reports = [self.answer(inputs[k],'A') for k in ('original','swapped')]
        result = judge.staged_review(self.state, plans=self.plans, reports=reports)
        self.assertEqual(result['verdict'],'inconsistent')
        del reports[1]['assessments']['B']['t2_body']
        with self.assertRaises(ValueError):
            judge.staged_review(self.state, plans=self.plans, reports=reports)

    def test_identical_decks(self):
        state = dict(self.state, B=self.state['A'], only_A={}, only_B={})
        def classify(label, data):
            self.assertEqual(label,'A')
            return self.plans[label]
        chosen = strategy.prepare(state, classify)
        self.assertEqual(chosen['A'],chosen['B'])

    def test_type_weights_are_chosen_blind_and_frozen(self):
        axes = dict(development=60, attack=80, defense=40, resources=20, interaction=50, early_response=50)
        calls = []
        for k in 'AB':
            self.state[k]['axes'] = dict(axes)
        def ask(system, data):
            calls.append(data)
            if len(calls) <= 2:
                self.assertEqual(system, strategy.CLASSIFY)
                self.assertNotIn('type_score', data)
                self.assertNotIn('axes', data['deck'])
                self.assertTrue(all(isinstance(v, str) for v in data['catalog'].values()))
                fast = len(calls) == 1
                plan = self.plans['A' if fast else 'B']
                return dict(plan, type='aggro' if fast else 'control',
                            weights=dict(development=20, attack=40 if fast else 5,
                                         defense=15, resources=5 if fast else 40,
                                         interaction=10, early_response=10), weight_reason='test roles')
            self.assertNotIn('scores', data)
            self.assertNotIn('alsa', data['A'])
            return self.answer(data, 'B' if len(calls) == 3 else 'A')
        result = judge.staged_review(self.state, ask, diagnostics=True)
        self.assertEqual(len(calls), 4)
        for call in calls[2:]:
            for label in 'AB':
                side = call[label]
                self.assertEqual(set(side), {'strategy', 'metrics', 'list'})
                self.assertNotIn('weights', side['strategy'])
                self.assertNotIn('weight_reason', side['strategy'])
                for metric in side['metrics'].values():
                    self.assertEqual(set(metric), {'relative', 'definition'})
                    self.assertTrue(all(isinstance(x,str) for group in metric['relative'].values()
                                        for x in group.values()))
        self.assertEqual(result['scores']['A']['overall'],61)
        self.assertEqual(result['scores']['B']['overall'],40)
        self.assertEqual(calls[2]['B'], calls[3]['A'])
        self.assertEqual(result['scores']['higher'], 'A')
        self.assertEqual(result['scores']['delta_A_B'], 21)
        self.assertEqual(result['scores']['B']['contributions']['resources'], 8)
        self.assertEqual(result['verdict'], 'B')
        self.assertEqual(result['scores']['common_higher'], 'tie')
        self.assertEqual(result['scores']['common_delta_A_B'], {'A':0, 'B':0})

    def test_reject_malformed_allocations(self):
        side = dict(self.state['A'], axes=dict.fromkeys(strategy.AXES, 50))
        good = dict.fromkeys(strategy.AXES, 15)
        good["defense"] = 25
        for weights in (None, {}, dict(good, alsa=5), dict(good, defense=21),
                        dict(good, attack=0, resources=40), dict(good, attack=41),
                        dict(good, attack=True), dict(good, attack=20.0)):
            with self.assertRaises(ValueError):
                strategy.select(side, dict(self.plans['A'], weights=weights, weight_reason='why'))
        with self.assertRaises(ValueError):
            strategy.select(side, dict(self.plans['A'], weights=good))

    def test_weight_dependent(self):
        for k in 'AB':
            self.state[k]['axes'] = dict.fromkeys(strategy.AXES, 50)
            self.state[k]['axes']['attack'] = 80 if k == 'A' else 20
            self.state[k]['axes']['defense'] = 20 if k == 'A' else 80
            weights = dict(development=15,attack=35 if k=='A' else 5,
                           defense=5 if k=='A' else 35,resources=15,
                           interaction=15,early_response=15)
            self.plans[k].update(weights=weights, weight_reason='test')
        result = judge.staged_review(self.state, plans=self.plans, diagnostics=True)
        self.assertEqual(result['scores']['common_higher'], 'weight_dependent')
        self.assertEqual(result['scores']['common_delta_A_B'], {'A':18,'B':-18})
        self.assertNotIn('shared_delta', result['swapped']['A'])
