import unittest
from card_value import TABLE, NAMES, card, evaluate


class CardValueTest(unittest.TestCase):
    def test_coverage(self):
        self.assertEqual(set(TABLE),set(NAMES))
        self.assertEqual(sum('gross' in card(n) for n in NAMES),300)
        self.assertNotIn('net',card('Forest'))
        self.assertEqual(card("He's Dead, Jim")['net'],0)
        self.assertEqual(card('Make It So')['net'],1.4)
        self.assertEqual(card('Ertai Resurrected')['gross'],0.9)

    def test_searches(self):
        for name,target,depth in [('Rutherford, Upgraded Ensign','Assembly Specialist',6),
                                  ('Spock, Always Your Friend','Make It So',4)]:
            result = evaluate({name:1,target:1,'Plains':38})
            self.assertAlmostEqual(result['cards'][name]['hand'],depth/39)
            self.assertEqual(card(name)['hand'],0.6)
        name = 'Andromedan Automatons'
        result = evaluate({name:3,'Plains':37})
        self.assertAlmostEqual(result['cards'][name]['hand']*3,60/39)

    def test_means(self):
        result = evaluate({'Make It So':2,"He's Dead, Jim":1,'Island':37})
        self.assertEqual(result['nonlands'],3)
        self.assertAlmostEqual(result['mean']['gross'],5.8/3,places=5)

    def test_invalid_decks(self):
        for deck in [{'Plains':40},{'Plains':39},{'unknown':40},{'Plains':41,'Island':-1}]:
            with self.assertRaises(ValueError):
                evaluate(deck)
