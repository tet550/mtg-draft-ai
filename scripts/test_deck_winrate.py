import unittest

from deck_winrate import parse


class DeckListTest(unittest.TestCase):
    def test_parse(self):
        names = [("Forest", "森"), ("U.S.S. Voyager, Lone Wanderer", "孤独な放浪者、U.S.S. ヴォイジャー")]
        text = ("デッキ\r\n20 Forest\n18x 森 (TRK) 310\n1 u.s.s. voyager lone wanderer (TRK) 12a\n"
                "1 孤独な放浪者、U.S.S.ヴォイジャー\n\nSideboard\n1 Forest\n")
        self.assertEqual(parse(text, names), [0] * 38 + [1] * 2)
        with self.assertRaises(ValueError):
            parse("40 Unknown Card", names)


if __name__ == "__main__":
    unittest.main()
