import unittest

import numpy as np

from calibrate_pick import PAIRS, fit_curves, predict


class CalibrationTest(unittest.TestCase):
    def test_limits_and_interpolation(self):
        curve = np.array([[.4, .3], [.6, .7]])
        np.testing.assert_allclose(predict(curve, np.array([0, .4, .5, .6, .8])),
                                   [0, .3, .5, .7, .75])

    def test_monotonic_and_game_weighted(self):
        records = [(color, {}, i, i+3) for color in PAIRS for i in range(1, 10)]
        scores = np.tile(np.linspace(.7, .4, 9), len(PAIRS))
        for curve in fit_curves(records, scores).values():
            self.assertTrue(np.all(np.diff(curve, axis=0) > 0))
            self.assertAlmostEqual(predict(curve, scores[:9]) @ np.arange(4, 13), 45)
