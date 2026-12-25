import unittest

from fetch_trk import parse_draft


class ParseDraftTest(unittest.TestCase):
    def test_keeps_only_fully_visible_packs(self):
        header = ('draft_id,event_type,event_match_wins,event_match_losses,pack_number,pick_number,pick,'
                  '"pack_card_Kirk, Captain",pack_card_Island,"pool_Kirk, Captain",pool_Island,user_n_games_bucket,user_game_win_rate_bucket\n')
        lines = [header,
                 'd,PremierDraft,7,1,0,0,"Kirk, Captain",2,12,0,0,100,0.56\n',
                 'd,PremierDraft,7,1,0,1,Island,1,12,1,0,100,0.56\n',
                 'd,PremierDraft,7,1,1,0,Island,1,12,1,1,100,0.56\n']
        names, tables, stats, _ = parse_draft(iter(lines))
        self.assertEqual(names, ["Kirk, Captain", "Island"])
        self.assertEqual(tables["packs"], [("d", "PremierDraft", "0", "0 0" + " 1" * 12)])
        self.assertEqual(tables["drafts"], [("d", "PremierDraft", "7", "1", "100", "0.56", "0 1 1")])
        self.assertEqual(stats["14枚見えていない開封を除外"], 1)


if __name__ == "__main__":
    unittest.main()
