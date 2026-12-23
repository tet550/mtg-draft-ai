import unittest
from collections import Counter

from trk_supply import selections, tables


class SupplyTest(unittest.TestCase):
    def test_wheel_and_remaining_copies(self):
        rank = {1: (0,), 2: (1,)}
        packs = [Counter()] * 14
        packs[0] = packs[8] = Counter([1, 2])
        self.assertEqual(selections(packs, rank)[8], 2)
        packs[0] = Counter([1, 1, 2])
        self.assertEqual(selections(packs, rank)[8], 1)

        paths = [[None]*40 + [1, 1], [None]*40 + [None, 1]]
        rows = list(tables(paths, rank))
        self.assertEqual(rows[41], '0 0 0 0 0')
        self.assertEqual(rows[40].split()[5:], ['1:0'])
        self.assertEqual(rows[39].split()[5:], ['1:0', '1:693'])
