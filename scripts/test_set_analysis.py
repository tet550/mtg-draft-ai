import json
from math import comb
import struct
import unittest
from unittest.mock import patch

import set_analysis as sa
from trk_mechanics import tags


class SetAnalysisTest(unittest.TestCase):
    def test_land_probability(self):
        self.assertEqual(sa.distinct_probability([8,9],12,6),0)
        self.assertAlmostEqual(sa.distinct_probability([1]*6,12,6),comb(34,6)/comb(40,12))
        self.assertAlmostEqual(sa.distinct_probability([8,9],2,2),72/comb(40,2))

    def test_text_matches(self):
        def match(text):
            return tags(dict(type='Sorcery',text=text))
        self.assertIn('transfer',match('Target opponent gains control of target nonland permanent you control.'))
        self.assertNotIn('transfer',match('Gain control of target nonland permanent an opponent controls.'))
        self.assertNotIn('reset',match('Exile target creature you control. Return that card.'))
        self.assertNotIn('destroy_enchantment',match('Each opponent sacrifices an artifact or enchantment.'))
        self.assertNotIn('removal',match('Exile target creature card from your graveyard.'))

    def test_pack_joint(self):
        first,second = map(sa.NAMES.index,(sa.MARU,sa.RULES))
        pack = struct.pack('<14H',first,second,*([0]*12))
        data = sa.supply(pack+bytes(28),dict.fromkeys(sa.NAMES,dict(tags=[],color='C',kind='spell',hybrid=False)))
        self.assertAlmostEqual(data['maru_and_rules'],1-0.5**24,places=6)
        self.assertEqual(data['cards'][sa.MARU]['mean'],12)
        with self.assertRaises(ValueError):
            sa.supply(pack[:-1],{})


@unittest.skipUnless(sa.CACHE.exists(),'Run scripts/trk_cards.py for full TRK integration')
class TRKIntegrationTest(unittest.TestCase):
    def test_catalog(self):
        result = sa.build(sa.cards())
        self.assertEqual(result['profile']['n'],341)
        self.assertEqual(len(result['pairs']),10)
        self.assertEqual(len(result['plans']['worlds']['payoffs']),14)
        self.assertEqual(len(result['combos']),10)
        self.assertEqual(sa.summary(result),(sa.ROOT/'data/trk/prior/summary.md').read_text(encoding='utf8'))
        self.assertNotIn('removal',result['cards']['Test of Priorities']['tags'])
        self.assertIn('removal',result['cards']['Common Goal']['tags'])
        self.assertIn('modal',result['cards']['Captain James T. Kirk']['tags'])

    def test_pool(self):
        data = sa.context({sa.MARU:1},[sa.RULES,'Ghost of Illyria','Open Communications'])
        self.assertFalse(data['maru']['pair_owned'])
        self.assertEqual({p['action'] for p in data['maru']['partners']},{'reset','transfer'})
        self.assertTrue(sa.context({sa.MARU:1,sa.RULES:1})['maru']['pair_owned'])
        self.assertEqual(data['plans']['beam']['payoffs'],0)
        self.assertEqual(sa.context({'Anthropological Mission':1,'Make It So':2})['engines']
                         ['Anthropological Mission']['other_sources'],2)
        self.assertEqual(sa.context({'Island':8,'Swamp':9,'The Destruction of Praxis':1,
                                     'Make It So':22},deck=True)['praxis']['p_six'],0)
        with self.assertRaises(ValueError):
            sa.context({'unknown':1})

    def test_judge(self):
        import judge
        from collections import Counter
        a = Counter({'Island':17,'Make It So':22,sa.MARU:1})
        b = Counter({'Island':17,'Make It So':22,sa.RULES:1})
        state = judge.evidence(a,b,json.loads(sa.CACHE.read_text(encoding='utf8')),42,20)
        self.assertNotIn('set_prior',judge.staged_review(state)['classification']['A'])
        setup = judge.staged_review(state,set_prior=True)
        self.assertFalse(setup['classification']['A']['set_prior']['maru']['partners'][0]['owned'])
        self.assertNotIn('set_prior',state['A'])
        self.assertNotIn('gih',json.dumps(setup['classification']))
        side = dict(list={},strategy=dict.fromkeys(('type','plan','limit','cards','primary','risk')),metrics={})
        with patch('strategy.select',return_value=side):
            data = judge.staged_review(state,plans={'A':{},'B':{}},set_prior=True)
        self.assertEqual(data['original']['A']['set_prior'],data['swapped']['B']['set_prior'])
        self.assertNotEqual(data['original']['A']['set_prior'],data['original']['B']['set_prior'])
