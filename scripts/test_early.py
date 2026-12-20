from collections import Counter
from itertools import combinations
from math import comb
import unittest

from early import probabilities, _no_chain


class EarlyTest(unittest.TestCase):
    def test_only_removal(self):
        deck = Counter({'Mountain':17, 'Planetary Bombardment':4, 'Horta':19})
        for h, result in zip((8,9), probabilities(deck).values()):
            expected = 1 - (comb(23,h)+comb(36,h)-comb(19,h))/comb(40,h)
            self.assertAlmostEqual(result['t2_interaction'], expected)
            self.assertEqual(result['t2_interaction'], result['t2_response'])

    def test_modal_card_cannot_be_used_twice(self):
        result = probabilities(Counter({'Plains':9, 'Swamp':8,
                                        'Locutus, the One Who Speaks':1, 'Horta':22}))
        for rates in result.values():
            self.assertGreater(rates['t2_interaction'], 0)
            self.assertEqual(rates['t2_interaction'], rates['t2_response'])
            self.assertEqual(rates['t2_then_t3_response'], 0)

    def test_token_not_a_removal_and_no_blocker(self):
        deck = Counter({'Mountain':17, 'Boarding Action':23})
        result = probabilities(deck)['play']
        self.assertGreater(result['t2_response'], .5)
        self.assertEqual(result['t2_interaction'], 0)
        self.assertEqual(probabilities(Counter({'Swamp':17,'Storied Veteran':23}))['play']['t2_response'],0)

    def test_no_color_switch_without_land_drop(self):
        rates = probabilities(Counter({'Mountain':9,'Swamp':8,'Worf, Honor-Bound Warrior':1,
                                       'The Duras Sisters':1, 'Horta':21}))['play']
        self.assertGreater(rates['t2_then_t3_response'],0)
        # Worf needs RR in UR. Lore needs 1UU, impossible after two Mountains.
        deck = Counter({'Mountain':9,'Island':8,'Worf, Honor-Bound Warrior':1,
                        'Lore, Positronic Provocateur':1,'Horta':21})
        self.assertEqual(probabilities(deck)['play']['t2_then_t3_response'],0)

    def test_count_matches_enumeration(self):
        # Cards 0,1,2 can start. 0 and 1 cannot be paired. 3 and 4 only follow.
        follow = {1:13, 2:22, 4:31}
        size = 7
        for draw in (True,False):
            for k in range(size+1):
                failures = 0
                for hand in combinations(range(size),k):
                    for top in (set(range(size))-set(hand) if draw else [None]):
                        available = list(hand) + ([top] if draw else [])
                        if not any(i!=j and follow.get(1<<i,0) & (1<<j)
                                   for i in hand for j in available):
                            failures += 1
                self.assertEqual(_no_chain(size,k,follow,draw), failures)
