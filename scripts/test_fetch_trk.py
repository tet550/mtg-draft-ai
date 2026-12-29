import unittest

from fetch_trk import BASICS, PACK_SIZE, PACKS, SEATS, parse_draft, parse_sealed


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
    def test_keeps_first_deck_and_counts_every_game(self):
        names = ["Kirk, Captain", "Spock", *sorted(BASICS)]
        zones = ("opening_hand", "drawn", "deck", "sideboard")
        header = ["draft_id", "event_type", "build_index", "won", *(f'"{z}_{name}"' for name in names for z in zones)]
        lines = [",".join(header) + "\n"]
        # 島16枚と、1枚を初手に、1枚をあとで引いたカーク。初めのデッキはカーク2枚、次のデッキはカーク1枚とスポック1枚。
        for build, won, kirk, spock in (("1", "True", 1, 1), ("0", "True", 2, 0), ("0", "False", 2, 0)):
            cards = {"Kirk, Captain": (1, 1, kirk, 2 - kirk), "Spock": (0, 0, spock, 1 - spock), "Island": (3, 2, 16, 0)}
            counts = [str(n) for name in names for n in cards.get(name, (0,) * len(zones))]
            lines.append(",".join(["s", "Sealed", build, won, *counts]) + "\n")
        _, tables, _, _ = parse_sealed(iter(lines))
        island = str(names.index("Island"))
        self.assertEqual(tables["sealed"], [("s", "Sealed", 2, 1, "0 0 1", " ".join(["0", "0"] + [island] * 16))])
        # カードごとの、プールの枚数、初めのデッキの枚数、引いた回数、そのうち勝った試合の回数
        self.assertEqual(tables["sealed_cards"][:2], [[2, 2, 6, 4], [1, 0, 0, 0]])


if __name__ == "__main__":
    unittest.main()
