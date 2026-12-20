from collections import Counter
import json
import unittest
from unittest.mock import patch

import fit
import judge
import type_values
from trk_cards import CACHE


class GateTests(unittest.TestCase):
    def test_threshold_and_no_combat(self):
        deck = Counter(Island=40)
        with patch.object(fit.tempo,'simulate',return_value=[
                dict(play=dict(mana_spent=6),draw=dict(mana_spent=v)) for v in (7,6.99)]) as sim:
            result = fit.gate(dict(A=deck,B=deck),42,100,6.5)
            self.assertFalse(sim.call_args.kwargs['combat'])
            self.assertEqual(result['rejected'],['B'])

    def test_invalid_threshold(self):
        with self.assertRaises(ValueError):
            fit.gate({},42,10,float('nan'))

    def test_unsupported_lands(self):
        with self.assertRaisesRegex(ValueError,'basic'):
            fit.gate(dict(A=Counter(Island=18,Mountain=10,Forest=12)),42,100,6.5)


class CardValuesTests(unittest.TestCase):
    def test_coverage(self):
        self.assertEqual(len(type_values.TABLE),300)
        plans = {k for rows in type_values.TABLE.values() for k in rows if k!='all'}
        self.assertEqual(plans,set(fit.ar.PLANS))

    def test_contexts(self):
        name = 'Starfleet Spanner Jockey'
        def value(posture,plan):
            return type_values.selected({name:2},posture,plan)[name]
        self.assertEqual(value('pressure',None)['value'],2)
        self.assertEqual(value('pressure','spells')['value'],3.5)
        self.assertEqual(value('attrition','spells')['value'],4)
        self.assertEqual(value('balanced','station')['value'],4)
        self.assertEqual(value('balanced','tokens')['source'],'all')


@unittest.skipUnless(CACHE.exists(),'Run scripts/trk_cards.py')
class StructureTests(unittest.TestCase):
    def setUp(self):
        self.deck = Counter({'Island':9,'Mountain':8,'Academy Instructor':5,
                             'Make It So':7,'Humpback Whales':11})
        self.plan = dict(type='UR',plan='spells',limit='speed',posture='attrition',
                         archetype='spells',cards=['Academy Instructor'])

    def test_fit(self):
        self.assertEqual(fit.fits(self.deck)['spells']['pct'],87.5)
        self.deck['Make It So'] = 0
        self.assertEqual(fit.fits(self.deck)['spells']['pct'],0)
        self.deck['Make It So'] = 12
        self.assertEqual(fit.fits(self.deck)['spells']['pct'],100)

    def test_card_selection(self):
        side = fit.profile(self.deck)
        chosen = fit.select(side,self.plan)
        card = chosen['card_values']['Academy Instructor']
        self.assertEqual((card['value'],card['baseline'],card['copies']),(4,3,5))
        self.assertNotIn('Island',chosen['card_values'])
        self.assertNotIn('type_values',chosen)
        self.assertNotIn('roles',chosen)
        self.assertEqual(chosen['support_cards']['payoff'],{'Academy Instructor':5})
        data = fit.request(side,{n:{} for n in self.deck})
        self.assertNotIn('type_values',data['deck'])
        with self.assertRaises(ValueError):
            fit.select(side,dict(self.plan,cards=['Marooned']))

    def test_pick_independent_options(self):
        state = fit.pick(self.deck,['Make It So','Marooned','Forest'])
        self.assertIn('Make It So',state['pack_values'])
        self.assertNotIn('Forest',state['pack_values'])
        self.assertNotIn('Marooned',state['pool_values'])
        ur = state['pairs']['UR']
        self.assertEqual(ur['fit']['spells']['pct'],87.5)
        for name in ('Make It So','Marooned'):
            self.assertEqual(ur['candidates'][name]['fit_after_pct']['spells'],94.1)
        self.assertNotIn('Forest',ur['candidates'])

    def test_comparison(self):
        side = fit.profile(self.deck)
        state = dict(format='TRK',scope=fit.GUIDE,A=side,B=side,only_A={},only_B={},
                     cards={n:{} for n in self.deck})
        result = judge.staged_review(state,plans=dict(A=self.plan,B=self.plan))
        for key in ('mana_spent','curve_gate','tempo','axes','overall'):
            self.assertNotIn(key,json.dumps(result['original']))
        self.assertEqual(result['original']['A']['posture'],'attrition')
