import unittest

import export_pick
from trk_cards import CACHE
from type_values import DATA


class ExportTests(unittest.TestCase):
    @unittest.skipUnless(CACHE.exists(),'Run scripts/trk_cards.py')
    def test_bundle(self):
        self.assertEqual((DATA/'pick_cards.txt').read_text().splitlines(),list(export_pick.rows()))

    def test_model_order(self):
        ar = export_pick.ar
        colors,coef,*plans = (DATA/'pick_model.txt').read_text().splitlines()
        self.assertEqual(colors.split(),list(ar.PAIRS))
        self.assertEqual(len(coef.split()),len(ar.PAIRS)+len(ar.PLANS)+1)
        self.assertEqual([row.split()[0] for row in plans],list(ar.PLANS))
        for row in plans:
            key,index,s,p = row.split()
            self.assertEqual((int(s),int(p)),ar.LIMITS[key])
            color = ar.PLANS[key][1].rstrip('+')
            self.assertEqual(int(index),ar.PAIRS.index(color) if color in ar.PAIRS else 10)
