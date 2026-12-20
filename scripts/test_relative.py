import unittest
from unittest.mock import patch
import early
import relative
import strategy
import tempo


class ReferenceTest(unittest.TestCase):
    def test_all_metrics_covered(self):
        ref = relative.distribution()
        keys = set(strategy.EARLY) | set(early.LABELS) | set(tempo.FIELDS + tempo.COMBAT)
        for key in keys:
            for s in ('play','draw'):
                self.assertIn(('all',key,s),ref)
        for key in strategy.AXES:
            self.assertEqual(ref['all',key,'both'][0],1390)
        self.assertEqual(ref['all','t4_four_lands','play'][2],0)

    def test_relative_only(self):
        stats = (100, 10, 4)
        for value, label in [(7,'かなり低め'),(9,'低め'),(10,'平均付近'),(11,'高め'),(13,'かなり高め')]:
            self.assertEqual(relative.band(value,stats), label)
        self.assertEqual(relative.band(None,stats), '未測定')
        self.assertEqual(relative.band(3,(100,3,0)), '基準内に差なし')
        self.assertEqual(relative.band(4,(100,3,0)), '基準内に差なし・比較対象外')
        self.assertEqual(relative.band(10,(29,10,4)), '参考標本不足')

    def test_color_sample(self):
        v = relative.context({'Forest':8,'Island':9}, 'attack', 65)
        self.assertEqual(v['同じ色ペア UG']['both'], '参考標本不足')
        self.assertEqual(v['TRK全体']['both'], '高め')

    def test_standard_and_optional_catalogs(self):
        keys = set(strategy.EARLY) | set(early.LABELS)
        timing = {k: 0.5 for k in keys}
        tempo_values = dict.fromkeys(tempo.FIELDS + tempo.COMBAT, 0.5)
        side = dict(list={}, creatures=0, noncreature_spells=0, curve_0_to_6plus=[],
                    play=timing, draw=timing, axes=dict.fromkeys(strategy.AXES,50),
                    tempo=dict(play=tempo_values, draw=tempo_values))
        state = dict(format='TRK Premier Draft', scope='', cards={}, A=side)
        raw = strategy.raw_metrics(side)
        self.assertEqual(len(raw),41)
        for full in (True,False):
            request = strategy.request(state,'A',full=full)
            self.assertEqual(set(request['catalog']), strategy.DEFAULT_METRICS)
            self.assertNotIn('defend_menace',request['scope'])
        self.assertEqual(len(strategy.metrics(side)),14)
        self.assertTrue({'power8_t4','attack_large','positive_power_t2','early_response',
                         't4_four_lands','defend_small'}.isdisjoint(strategy.metrics(side)))
        minimal = dict(side)
        del minimal['tempo'], minimal['axes']
        self.assertEqual(strategy.request(dict(state,A=minimal),'A',full=True)['catalog'],
                         request['catalog'])
        self.assertEqual(len(strategy.metrics(minimal)),5)
        with patch.dict(strategy.SET_DEFENSE, {'TRK':{'defend_menace'}}):
            self.assertIn('defend_menace',strategy.request(state,'A')['catalog'])
            self.assertNotIn('defend_trample',strategy.metrics(side))
