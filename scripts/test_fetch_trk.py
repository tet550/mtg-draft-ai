import unittest

from fetch_trk import PACK_SIZE, PACKS, SEATS, parse_draft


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


if __name__ == "__main__":
    unittest.main()
