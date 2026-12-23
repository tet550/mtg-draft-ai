import unittest

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "NumPy needed to regenerate empirical distributions")
class EmpiricalTest(unittest.TestCase):
    def test_wheel_and_suffix(self):
        from trk_empirical import histograms, increments
        packs = np.zeros((2, 42, 14), dtype=np.uint8)
        packs[:, 1, :2] = [[9, 5], [9, 9]]
        packs[:, 9, 0] = 9
        hist = histograms(increments(packs))
        # First history has only one 9. Second has two distinct copies.
        self.assertEqual(hist[0, 8, :3].tolist(), [0, 1, 1])
        self.assertEqual(hist[0, 4, 2], 2)
        # When the first visit is outside the suffix the returning 9 remains.
        self.assertEqual(hist[1, 8, 1], 2)
        self.assertTrue((hist[41, :, 0] == 2).all())
