import unittest

from benchmark_picks import baseline, replay


class TestReplay(unittest.TestCase):
    def test_weight_per_copy(self):
        self.assertEqual(baseline([1, 1, 2], [3, 3, 4], 2), (1, 0.4))

    def test_missing_pick(self):
        with self.assertRaisesRegex(ValueError, 'Missing pick'):
            next(replay({'draft': {}}))

    def test_unavailable_choice(self):
        with self.assertRaisesRegex(ValueError, 'Invalid observation'):
            next(replay({'draft': dict.fromkeys(range(42), ([0]*14, 1))}))
