import importlib.util
import unittest

import benchmark_reviews as bench


@unittest.skipUnless(importlib.util.find_spec('numpy'),'optional benchmark dependency')
class ReviewBenchmarkTests(unittest.TestCase):
    def test_ties(self):
        self.assertEqual(bench.ranks([1,0,1,.5]).tolist(),[3.5,1,3.5,2])

    def test_brier_uses_games(self):
        import numpy as np
        w,n,p = map(np.array,([1,0],[3,1],[.75,.25]))
        brier,mae,*_ = bench.metrics(w,n,p)
        self.assertAlmostEqual(brier,(.25**2+2*.75**2+.25**2)/4)
        self.assertAlmostEqual(mae,100/3)

    def test_identical_loss(self):
        import numpy as np
        self.assertEqual(bench.interval(np.zeros(3),np.ones(3)).tolist(),[0,0])
