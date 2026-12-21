import unittest

import numpy as np
from fit_residual import COPY, INDEX, PRIOR, KEYS, copies, features


class ResidualTest(unittest.TestCase):
    def test_extra_copies(self):
        counts = np.arange(8, dtype=np.uint8).reshape(2, 4)
        slots = copies(counts)
        np.testing.assert_array_equal(slots.sum(axis=2), counts)
        np.testing.assert_array_equal(slots[-1,-1], [1,1,1,4])

    def test_prior_and_basic_lands(self):
        self.assertTrue(COPY.keys() <= INDEX.keys())
        name = "L'Rell, Fierce Visionary"
        self.assertEqual(PRIOR[INDEX[name], KEYS.index('sacrifice')], 4.5)
        cnt, _ = features([('BR', {name: 2, 'Mountain': 9, 'Swamp': 8}, 1, 1)])
        self.assertEqual(cnt.sum(), 2)
