from collections import Counter
import unittest
from benchmark_ratings import points
from ratings import ARTIFACTS, GROUPS, ROLES, WEIGHTS, reference, roles, score
from tempo import IDS


class RatingsTest(unittest.TestCase):
    def test_effects(self):
        self.assertTrue(set(ROLES) <= IDS.keys())
        self.assertTrue(ARTIFACTS <= IDS.keys())
        self.assertEqual(roles(Counter({'Fugitive Listener': 2}))['discard'], 1.5)
        self.assertEqual(roles(Counter({'Guidance Failure': 1}))['delay'], 1)
        self.assertEqual(roles(Counter({'Plasma Cascade': 1}))['extra'], 0)

    def test_deck_dependent_search(self):
        self.assertEqual(roles({'Andromedan Automatons': 1})['extra'], 0)
        self.assertAlmostEqual(roles({'Andromedan Automatons': 3})['extra'], 60/39)
        deck = {'Rutherford, Upgraded Ensign': 1, 'Assembly Specialist': 1}
        self.assertAlmostEqual(roles(deck)['extra'], 6/39)

    def test_scoring(self):
        for weights in WEIGHTS.values():
            self.assertEqual(sum(weights), 100)
            self.assertEqual(len(weights), len(GROUPS))
        raw = {field:0 for fields in GROUPS.values() for field in fields}
        raw['quality'] = 0
        ref = reference([raw,dict(raw,quality=2)])
        scores = score(raw,ref)
        self.assertEqual(scores['balanced'],50)
        self.assertEqual(scores['overall'],44)
        self.assertEqual(score(dict(raw,quality=8),ref)['balanced'],50)
        self.assertEqual(points([scores,scores],'overall',(0,1)),.5)


if __name__ == '__main__':
    unittest.main()
