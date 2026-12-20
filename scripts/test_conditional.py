import json
import unittest
from collections import Counter
from unittest.mock import patch

import card_metrics
import conditional as cv
import judge
from trk_cards import CACHE
from legacy_conditions import Support
from trk_mechanics import MARU, RULES


class PriorTest(unittest.TestCase):
    def test_static(self):
        self.assertEqual(len(cv.RULE),134)
        for name in cv.TABLE:
            p = cv.prior(name)
            self.assertLessEqual(p['floor'],p['base'])
            self.assertLessEqual(p['base'],p['ceiling'])
            if name not in cv.RULE:
                self.assertEqual(p['base'],p['original'])
        with patch('card_metrics.observed',side_effect=AssertionError):
            result = card_metrics.load(('grade','base','ceiling'))
            self.assertEqual(result[MARU],dict(grade=(0.5,None),base=(1.5,None),ceiling=(4.5,None)))


    def test_llm_adjustment(self):
        item = dict(card=MARU,direction='up',reason='譲渡役あり')
        self.assertEqual(cv.validate([item],{MARU}),[item])
        self.assertEqual(cv.validate([],{MARU}),[])
        for bad in (None,[item,item],[dict(item,score=3)],[dict(item,direction='x')],
                    [dict(item,reason=' ')],[dict(item,card=RULES)]):
            with self.assertRaises(ValueError):
                cv.validate(bad,{MARU})

    def test_adjustment_side(self):
        a = dict(list={MARU:1},conditional={})
        b = dict(list={RULES:1},conditional={})
        state = dict(A=a,B=b,cards={MARU:{},RULES:{}},only_A={},only_B={})
        def ask(data):
            keys = 'plan_A plan_B key_difference fast_opponent stalled_board removal_heavy counterargument uncertainty'
            return dict(dict.fromkeys(keys.split(),'test'),winner='tie',cards=[MARU],
                        adjustments={'A':[dict(card=next(iter(data['A']['list'])),direction='hold',reason='test')],'B':[]})
        self.assertEqual(judge.review(state,ask)['verdict'],'tie')
        with self.assertRaises(ValueError):
            judge.review(state,lambda _:ask(state))


@unittest.skipUnless(CACHE.exists(),'Run scripts/trk_cards.py for TRK integration')
class ConditionsTest(unittest.TestCase):
    def test_maru(self):
        for partner,level in [('Island','floor'),('Ghost of Illyria','base'),(RULES,'ceiling')]:
            deck = Counter([MARU,partner]+['Island']*38)
            self.assertEqual(Support(deck,deck=True).level(MARU),level)
        self.assertEqual(Support({MARU:1}).level(MARU),'base')
        with patch.object(Support,'level',side_effect=AssertionError):
            offered = cv.evidence({},[MARU,RULES])
            self.assertEqual(offered['owned'],{})
            self.assertEqual(offered['offered'][RULES],cv.LABELS['rules'])
            self.assertEqual(cv.evidence({MARU:1},[RULES])['offered'],{RULES:cv.LABELS['rules']})

    def test_copy(self):
        name = 'Andromedan Automatons'
        s = Support({name:2})
        self.assertEqual(s.level(name),'base')
        self.assertEqual(s.level(name,offered=True),'ceiling')

    def test_land_names_and_mission(self):
        name = 'The Destruction of Praxis'
        self.assertEqual(Support({name:1,'Swamp':39},deck=True).level(name),'floor')
        pool = {n:1 for n in list(k for k,v in cv.KINDS.items() if v=='land')[:7]}
        self.assertEqual(Support(pool).level(name,True),'ceiling')
        mission = 'Anthropological Mission'
        self.assertEqual(Support({mission:1,'Make It So':8}).value(mission,'noncreature'),8)
        with self.assertRaises(ValueError):
            Support({mission:1},deck=True)

    def test_ship_competition(self):
        name = 'Suurok-Class Science Vessel'
        pool = {name:3,'Fugitive Listener':16}
        self.assertEqual(Support(pool).value(name,'ship_support'),14)

    def test_blind_and_swap(self):
        a = Counter([MARU,RULES]+['Island']*38)
        b = Counter([MARU]+['Island']*39)
        state = judge.evidence(a,b,json.loads(CACHE.read_text(encoding='utf8')),42,20)
        self.assertEqual(judge.staged_review(state,use_conditional=True),judge.staged_review(state))
        side = dict(list={},strategy=dict.fromkeys(('type','plan','limit','cards','primary','risk')),metrics={})
        with patch('strategy.select',return_value=side):
            out = judge.staged_review(state,plans={'A':{},'B':{}},use_conditional=True)
        first = out['original']['A']['conditional']
        self.assertEqual(first,out['swapped']['B']['conditional'])
        self.assertNotEqual(first,out['original']['B']['conditional'])
        self.assertIn('adjustments',out['system'])
        self.assertEqual(first['owned'][MARU],cv.LABELS['maru'])
        self.assertNotIn('conditional',state['A'])
