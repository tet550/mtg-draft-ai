import argparse
import unittest
from unittest.mock import patch
import build_card_stats
import card_metrics as cm
import judge
import pick


class CardMetricsTest(unittest.TestCase):
    def test_by_copy(self):
        games = iter([['won','deck_A','opening_hand_A','drawn_A'],
                      ['True','3','1','1'],['False','1','0','1'],['False','0','1','0']])
        drafts = iter([['pick','pick_number'],['A','0'],['A','4']])
        row = build_card_stats.aggregate(games,drafts,['A'])['A']
        self.assertEqual(row,[1,1,2,1,1,1,2,6])
        out = cm.observed(dict(zip('oh oh_wins gd gd_wins gnd gnd_wins taken pick_sum'.split(),row)))
        self.assertEqual(out['gih'],(2/3,3))
        self.assertEqual(out['ata'],(3,2))
        self.assertAlmostEqual(out['iwd'][0],-1/3)
        self.assertEqual(out['iwd'][1],1)

    def test_opt_in(self):
        name = 'The Naked Time'
        original = {name:{},'Forest':{}}
        self.assertIs(cm.attach(original,(),100),original)
        cm.load.cache_clear()
        with patch.object(cm,'observed',side_effect=AssertionError):
            details = cm.attach(original,('grade',),100)
        self.assertEqual(original[name],{})
        self.assertNotIn('card_reference',details['Forest'])
        item = pick.observation(0,[cm.NAMES.index(name)],{},'',details)['pack'][0]
        self.assertEqual(set(item['card_reference']),{'grade'})
        masked = cm.attach(original,('iwd',),1000000)
        self.assertEqual(masked[name]['card_reference'],{'iwd':'参考標本不足'})

    def test_validation(self):
        for invalid in ['grade,grade','grade,typo','']:
            with self.assertRaises(argparse.ArgumentTypeError):
                cm.selection(invalid)
        with self.assertRaises(argparse.ArgumentTypeError):
            cm.positive('0')

    def test_blind_classification(self):
        name = 'The Naked Time'
        state = dict(A={'list':{name:1}},B={'list':{name:1}},cards={name:{}},scope='',
                     only_A={},only_B={},format='TRK')
        side = dict(list={name:1},metrics={},strategy=dict.fromkeys(
            ('type','plan','limit','cards','primary','risk')))
        def classify(state,label):
            self.assertNotIn('card_reference',state['cards'][name])
            return {}
        with patch('strategy.request',side_effect=classify),patch('strategy.select',return_value=side):
            out = judge.staged_review(state,plans={'A':{},'B':{}},card_keys=('gih',))
        for order in ('original','swapped'):
            self.assertEqual(set(out[order]['cards'][name]['card_reference']),{'gih'})
        self.assertNotIn('card_reference',state['cards'][name])

    def test_snapshot(self):
        self.assertEqual(set(cm.load(cm.OBSERVED)),set(cm.NAMES))
        result = cm.compare(('grade','gih'),100,'all')[0]
        self.assertEqual(result['cards'],293)
        self.assertAlmostEqual(result['pearson'],0.6271)
