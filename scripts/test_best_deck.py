import random
import unittest

import best_deck as b
from deck_winrate import evaluate, main_colors


class BestDeckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = list(b.load_tables(0, 50))

    def test_draft_reproduces_real_picks(self):
        """17Lands の利用者と同じカードを取れば、どの手番のパックも実測のままで、利用者のピックを再現する。"""
        for table in self.tables:
            seen = []

            def choose(step, pack):
                seen.append(sorted(pack))
                return pack.index(table.picks[step])

            self.assertEqual(b.draft(table, choose), list(table.picks))
            self.assertEqual(seen, [sorted(pack) for pack in table.packs])

    def test_score_matches_deck_winrate(self):
        rng, compared = random.Random(0), 0
        visits = b.visits(self.tables[1])
        for colors in ("WU", "G", "UBR"):
            mode = b.Mode({c for v in visits for c in v.pack}, colors, "", 16)
            for _ in range(30):
                cards = rng.choices(mode.spells, k=mode.size) + rng.sample(mode.nonbasic, min(2, len(mode.nonbasic)))
                win, _, split = mode.score(*mode.total(cards))
                ids = mode.ids(cards, split)
                if main_colors(ids, {i: b.TRAITS[i] for i in ids}) == colors:
                    self.assertAlmostEqual(win, evaluate(ids, b.CARDS, b.MODEL)[0], places=9)
                    compared += 1
        self.assertGreater(compared, 40)


if __name__ == "__main__":
    unittest.main()
