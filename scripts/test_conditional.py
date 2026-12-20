import json
import unittest
from collections import Counter
from unittest.mock import patch

import card_metrics
import conditional as cv
import judge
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


@unittest.skipUnless(cv.CACHE.exists(),'Run scripts/trk_cards.py for TRK integration')
class ConditionsTest(unittest.TestCase):
    def test_maru(self):
        for partner,level in [('Island','floor'),('Ghost of Illyria','base'),(RULES,'ceiling')]:
            deck = Counter([MARU,partner]+['Island']*38)
            self.assertEqual(cv.Support(deck,deck=True).level(MARU),level)
        self.assertEqual(cv.Support({MARU:1}).level(MARU),'base')
        offered = cv.evidence({},[MARU,RULES])['offered']
        self.assertEqual(offered[MARU]['support'],0)
        self.assertEqual(offered[RULES]['support'],0)
        self.assertEqual(cv.evidence({MARU:1},[RULES])['offered'][RULES]['assessment'],'好条件候補')

    def test_copy(self):
        name = 'Andromedan Automatons'
        s = cv.Support({name:2})
        self.assertEqual(s.level(name),'base')
        self.assertEqual(s.level(name,offered=True),'ceiling')

    def test_land_names_and_mission(self):
        name = 'The Destruction of Praxis'
        self.assertEqual(cv.Support({name:1,'Swamp':39},deck=True).level(name),'floor')
        pool = {n:1 for n in list(k for k,v in cv.KINDS.items() if v=='land')[:7]}
        self.assertEqual(cv.Support(pool).level(name,True),'ceiling')
        mission = 'Anthropological Mission'
        self.assertEqual(cv.Support({mission:1,'Make It So':8}).report(mission)['support'],8)
        with self.assertRaises(ValueError):
            cv.Support({mission:1},deck=True)

    def test_ship_competition(self):
        name = 'Suurok-Class Science Vessel'
        pool = {name:3,'Fugitive Listener':16}
        self.assertEqual(cv.Support(pool).report(name)['support'],14)

    def test_blind_and_swap(self):
        a = Counter([MARU,RULES]+['Island']*38)
        b = Counter([MARU]+['Island']*39)
        state = judge.evidence(a,b,json.loads(cv.CACHE.read_text(encoding='utf8')),42,20)
        self.assertEqual(judge.staged_review(state,use_conditional=True),judge.staged_review(state))
        side = dict(list={},strategy=dict.fromkeys(('type','plan','limit','cards','primary','risk')),metrics={})
        with patch('strategy.select',return_value=side):
            out = judge.staged_review(state,plans={'A':{},'B':{}},use_conditional=True)
        first = out['original']['A']['conditional']
        self.assertEqual(first,out['swapped']['B']['conditional'])
        self.assertNotEqual(first,out['original']['B']['conditional'])
        self.assertNotIn('grade',first['owned'][MARU])
        self.assertNotIn('conditional',state['A'])
