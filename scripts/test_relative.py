import unittest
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
