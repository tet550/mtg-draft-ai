import random
import unittest

import best_deck as b
from deck_winrate import evaluate, main_colors


class BestDeckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.opened = b.open_packs(1, b.load_packs())
        cls.table = b.visits(cls.opened)

    def test_wheel_matches_draft(self):
        for visit in self.table[:b.WHEEL]:
            for i, card in enumerate(visit.pack):
                seen = []

                def choose(step, pack):
                    if step == visit.step + b.SEATS:
                        seen.append(sorted(pack))
                    return pack.index(card) if step == visit.step else 0

                b.draft(self.opened, choose)
                self.assertEqual(seen, [sorted(b.wheel(visit.pack, i, visit.step))])

    def test_score_matches_deck_winrate(self):
        rng, compared = random.Random(0), 0
        for colors in ("WU", "G"):
            mode = b.Mode({c for v in self.table for c in v.pack}, colors, 16)
            for _ in range(30):
                cards = rng.choices(mode.spells, k=mode.size) + rng.sample(mode.nonbasic, min(2, len(mode.nonbasic)))
                win, _, split = mode.score(*mode.total(cards))
                ids = mode.ids(cards, split)
                if main_colors(ids, {i: b.TRAITS[i] for i in ids}) == colors:
                    self.assertAlmostEqual(win, evaluate(ids, b.CARDS, b.MODEL)[0], places=9)
                    compared += 1
        self.assertGreater(compared, 20)


if __name__ == "__main__":
    unittest.main()
