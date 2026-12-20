import json
import unittest
from collections import Counter
from unittest.mock import patch

import archetypes as ar
import judge
from trk_cards import CACHE, NAMES


class SnapshotTests(unittest.TestCase):
    def test_summary(self):
        self.assertEqual(sum(ar.group_stats(c,'all',1)['games'] for c in ar.PAIRS),96073)
        self.assertEqual(ar.summary()+'\n',ar.DATA.with_suffix('.md').read_text(encoding='utf8'))
        self.assertIsNone(ar.group_stats('UR','all',10000)['wr_pct'])
        self.assertIsNone(ar.card_stats('UR','spells','Academy Instructor',2000)['iwd_pp'])

    def test_colors(self):
        self.assertEqual(ar.pair('ru'),'UR')
        with self.assertRaises(ValueError):
            ar.pair('RR')


@unittest.skipUnless(CACHE.exists(),'Run scripts/trk_cards.py for TRK integration')
class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.name = 'Academy Instructor'
        self.reviews = ar.reading(ar.DATA.with_name('role_feedback.json'),100)
        self.deck = Counter({'Island':9,'Mountain':8,self.name:2,'Make It So':9,
                             'Humpback Whales':12})

    def test_aggregate(self):
        packed = [(NAMES.index(n),q,int(n==self.name)) for n,q in self.deck.items()]
        groups,stats = ar.aggregate([('draft','RU',True,packed),('draft','UR',False,packed)])
        self.assertEqual(groups['UR','spells'],(1,2,1))
        self.assertEqual(groups['UR','all'],(1,2,1))
        self.assertEqual(stats['UR','spells',NAMES.index(self.name)],[2,1,2,1])

    def test_overlap(self):
        counts = ar.profile({'Island':9,'Swamp':8,'The Destruction of Praxis':1})
        self.assertEqual(counts['worlds']['source'],2)
        self.assertNotIn('worlds',ar.matches(counts))
        self.assertEqual(ar.index()['Hologram Janeway']['power8'],('source','payoff'))

    def test_feedback(self):
        item = dict(color='UR',plan='spells',card=self.name,direction='up',reason='test')
        self.assertEqual(len(ar.validated_feedback([item],100)),1)
        for bad in ([item,item],[dict(item,color='WU')],[dict(item,plan='bad')],[dict(item,direction='5')]):
            with self.assertRaises(ValueError):
                ar.validated_feedback(bad,100)
        with self.assertRaises(ValueError):
            ar.validated_feedback([item],10000)
        self.assertEqual(len(self.reviews),12)
        self.assertEqual(ar.role_card('UR','spells',self.name)['card_outside_plan']['gih_n'],214)

    def test_evidence(self):
        ev = ar.evidence(self.deck,deck=True,feedback=self.reviews)
        self.assertEqual(set(ev['colors']),{'UR'})
        entry = next(x for x in ev['contexts'] if x['plan']=='spells')['cards'][self.name]
        self.assertEqual(entry['prior_review']['direction'],'up')
        self.deck['Make It So'] -= 1
        self.deck['Island'] += 1
        self.assertNotIn('spells',[c['plan'] for c in ar.evidence(self.deck,deck=True)['contexts']])
        self.assertIn('candidate_roles',ar.evidence({},[self.name]))
        self.assertFalse(ar.evidence({'Island':17},deck=True)['colors'])

    def test_blind(self):
        second = Counter({'Forest':9,'Swamp':8,'Moopsy':23})
        state = judge.evidence(self.deck,second,json.loads(CACHE.read_text(encoding='utf8')),42,10)
        self.assertEqual(judge.staged_review(state),judge.staged_review(state,use_archetypes=True))
        side = dict(list={},strategy=dict.fromkeys(('type','plan','limit','cards','primary','risk')),metrics={})
        with patch('strategy.select',return_value=side):
            inputs = judge.staged_review(state,plans={'A':{},'B':{}},use_archetypes=True)
            default = judge.staged_review(state,plans={'A':{},'B':{}})
        self.assertNotIn('archetypes',default['original']['A'])
        self.assertEqual(inputs['original']['A'],inputs['swapped']['B'])
        self.assertEqual(set(inputs['original']['B']['archetypes']['colors']),{'BG'})
        self.assertIn('adjustments',inputs['system'])
