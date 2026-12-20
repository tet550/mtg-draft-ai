from collections import Counter
import unittest

from trk_alsa import last_seen


class LastSeenTest(unittest.TestCase):
    def test_partial_wheel(self):
        packs = [Counter() for _ in range(14)]
        packs[0] = Counter(a=2, b=1)
        packs[8] = Counter(a=1)
        packs[7] = Counter(c=1)
        self.assertCountEqual(last_seen(packs), [
            ('a', 1, 1), ('a', 9, 1), ('b', 1, 1), ('c', 8, 1)
        ])

    def test_invalid_return(self):
        packs = [Counter() for _ in range(14)]
        packs[13] = Counter(a=1)
        with self.assertRaises(ValueError):
            list(last_seen(packs))


if __name__ == '__main__':
    unittest.main()
