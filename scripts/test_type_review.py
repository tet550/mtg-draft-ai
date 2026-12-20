import unittest
import tempfile
from pathlib import Path

import fit
import type_review as review
import type_values
from trk_cards import CACHE


class ReviewTests(unittest.TestCase):
    def test_record(self):
        self.assertEqual(review.report(),review.PATH.with_suffix('.md').read_text(encoding='utf8'))
        self.assertIsNone(review.evidence('UR','all','Kobayashi Maru Scenario'))

    def test_reject_wrong_direction(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'bad.tsv'
            header,row = review.PATH.read_text(encoding='utf8').splitlines()[:2]
            vals = row.split('\t')
            vals[4] = '3.0'
            path.write_text(header+'\n'+'\t'.join(vals)+'\n',encoding='utf8')
            with self.assertRaises(ValueError):
                review.load(path)

    def test_color_reversal_and_no_mutation(self):
        n = 'Stray from History'
        def grade(color):
            return type_values.selected({n:1},'balanced',None,color)[n]['value']
        self.assertEqual([grade(c) for c in ('UB','BR','WB',None)],[4,3,3,3.5])

    def test_no_stacking_or_transfer(self):
        n = 'The Naked Time'
        def grade(color):
            return type_values.selected({n:2},'balanced','landfall',color)[n]
        self.assertEqual(grade('RG')['value'],2.5)
        self.assertEqual(grade('RG')['prior'],3)
        self.assertEqual(grade('WR')['value'],3)
        self.assertNotIn('review',grade('WR'))

    @unittest.skipUnless(CACHE.exists(),'Run scripts/trk_cards.py')
    def test_blind_and_opt_out(self):
        n = 'Academy Instructor'
        deck = {'Island':9,'Mountain':8,n:2,'Make It So':9,'Humpback Whales':12}
        current = fit.profile(deck)
        prior = fit.profile(deck,reviewed=False)
        details = {k:{} for k in deck}
        self.assertEqual(fit.request(current,details),fit.request(prior,details))
        plan = dict(type='UR',plan='cast',limit='speed',cards=[n],
                    posture='balanced',archetype='spells')
        self.assertEqual(fit.select(current,plan)['card_values'][n]['value'],4.5)
        self.assertEqual(fit.select(prior,plan)['card_values'][n]['value'],4)
        self.assertEqual(len(fit.pick({},[n])['color_reviews']),2)
        self.assertNotIn('color_reviews',fit.pick({},[n],reviewed=False))
