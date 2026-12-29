import gzip
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from fetch_trk import BASICS, PACK_SIZE, PACKS, SEATS, keep_places, parse_draft, parse_sealed


class ParseDraftTest(unittest.TestCase):
    def test_reads_packs_seen_at_every_pick(self):
        header = ('draft_id,event_type,event_match_wins,event_match_losses,pack_number,pick_number,pick,'
                  '"pack_card_Kirk, Captain",pack_card_Island,"pool_Kirk, Captain",pool_Island,user_n_games_bucket,user_game_win_rate_bucket\n')
        lines, picks, packs = [header], [], []
        for turn in range(PACKS * PACK_SIZE):
            k = turn % PACK_SIZE
            # 1〜8手目はカーク1枚と島、カークを取る。8手後に回ってくるパックは島だけで、島を取る。
            kirk = int(k < SEATS)
            island = PACK_SIZE - k - kirk
            name = '"Kirk, Captain"' if kirk else "Island"
            lines.append(f"d,PremierDraft,7,1,{turn // PACK_SIZE},{k},{name},{kirk},{island},0,0,100,0.56\n")
            picks.append(str(1 - kirk))
            packs.append(" ".join(["0"] * kirk + ["1"] * island))
        lines.append('e,PremierDraft,0,3,0,0,Island,1,13,0,0,10,0.5\n')
        names, tables, stats, _ = parse_draft(iter(lines))
        self.assertEqual(names, ["Kirk, Captain", "Island"])
        self.assertEqual(tables["packs"], [("d", "PremierDraft", " ".join(picks), "|".join(packs))])
        self.assertEqual(tables["drafts"], [("d", "PremierDraft", "7", "1", "100", "0.56", " ".join(picks)),
                                            ("e", "PremierDraft", "0", "3", "10", "0.5", "1")])
        self.assertEqual(stats["packs から除いたドラフト（42手そろっていない）"], 1)


class ParseSealedTest(unittest.TestCase):
    def test_reads_first_deck_and_every_game(self):
        names = ["Kirk, Captain", "Spock", *sorted(BASICS)]
        zones = ("opening_hand", "drawn", "deck", "sideboard")
        header = ["draft_id", "event_type", "match_number", "game_number", "on_play", "main_colors", "splash_colors",
                  "user_n_games_bucket", "user_game_win_rate_bucket", "build_index", "won",
                  *(f'"{z}_{name}"' for name in names for z in zones)]
        lines = [",".join(header) + "\n"]
        # 島16枚と、1枚を初手に、1枚をあとで引いたカーク。初めのデッキはカーク2枚、次のデッキはカーク1枚とスポック1枚。
        for match, build, won, kirk, spock in (("1", "1", "True", 1, 1), ("2", "0", "True", 2, 0), ("3", "0", "False", 2, 0)):
            cards = {"Kirk, Captain": (1, 1, kirk, 2 - kirk), "Spock": (0, 0, spock, 1 - spock), "Island": (3, 2, 16, 0)}
            counts = [str(n) for name in names for n in cards.get(name, (0,) * len(zones))]
            lines.append(",".join(["s", "Sealed", match, "1", "True", "U", "", "50", "0.56", build, won, *counts]) + "\n")
        _, tables, _, _ = parse_sealed(iter(lines))
        island = str(names.index("Island"))
        first, second = (" ".join(cards + [island] * 16) for cards in (["0", "0"], ["0", "1"]))
        self.assertEqual(tables["sealed"], [("s", "Sealed", 2, 1, "50", "0.56", "0 0 1", first)])
        self.assertEqual(tables["sealed_decks"], [("s", "1", "U", "", second), ("s", "0", "U", "", first)])
        hand, drawn = " ".join(["0"] + [island] * 3), " ".join(["0"] + [island] * 2)
        self.assertEqual(tables["sealed_games"], [("s", build, match, "1", 1, won, hand, drawn)
                                                  for match, build, won in (("1", "1", 1), ("2", "0", 1), ("3", "0", 0))])


class KeepPlacesTest(unittest.TestCase):
    def test_rows_keep_their_places(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch("fetch_trk.OUT", Path(folder)):
            with gzip.open(Path(folder) / "packs.csv.gz", "wt", encoding="utf8") as stream:
                stream.write("draft_id\na\nd\nb\nc\n")
            # d が消え、x、y、z が加わる。
            self.assertEqual(keep_places("packs", list(map(tuple, "zyxcba"))), list(map(tuple, "azbcxy")))


if __name__ == "__main__":
    unittest.main()
