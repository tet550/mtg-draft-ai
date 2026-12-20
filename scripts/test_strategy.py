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
                                 risk=dict(id='t4_four_lands',why='mana'))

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
                self.assertEqual(system, strategy.CLASSIFY)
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
        self.assertEqual(result['profiles']['A']['metrics']['t2_body']['value']['play'],
                         self.state['A']['play']['t2_body'])

    def test_invalid_plan(self):
        for key in ('t2_body','alsa','attack_small','missing'):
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
