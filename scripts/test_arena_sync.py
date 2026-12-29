import json
import tempfile
import unittest
from pathlib import Path

from arena_sync import PACK, TURNS, Draft, follow

IDS = {1000 + i: i for i in range(PACK)}
# パックは14枚から1手ごとに1枚減り、どの手番も初めのカードを取る
PACKS = [[1000 + i for i in range(k % PACK, PACK)] for k in range(TURNS)]
PICKS = [pack[0] for pack in PACKS]


def human(name="d"):
    """対人ドラフトのログの行。手番ごとに、届いたパックと取ったカードの2行で、最後に取ったカードの一覧。"""
    for turn, pack in enumerate(PACKS):
        where = {"Pack": turn // PACK + 1, "Pick": turn % PACK + 1}
        seen = {"draftId": name, "SelfPick": where["Pick"], "SelfPack": where["Pack"], "PackCards": ",".join(map(str, pack))}
        yield f"[UnityCrossThreadLogger]Draft.Notify {json.dumps(seen)}\n"
        request = json.dumps({"DraftId": name, "GrpIds": pack[:1], **where})
        yield f"[UnityCrossThreadLogger]==> EventPlayerDraftMakePick {json.dumps({'id': 'x', 'request': request})}\n"
    yield json.dumps({"InternalEventName": "PremierDraft_TRK", "CurrentModule": "DeckSelect", "CardPool": PICKS}) + "\n"


def bot():
    """ボットとのドラフトのログの行。初めの状態のあと、取ったカードと、取ったあとの状態の2行ずつ。"""
    for turn in range(TURNS + 1):
        status = {"EventName": "QuickDraft_TRK", "DraftStatus": "PickNext", "PackNumber": turn // PACK, "PickNumber": turn % PACK,
                  "DraftPack": [str(c) for c in PACKS[turn]] if turn < TURNS else [], "PickedCards": [str(c) for c in PICKS[:turn]]}
        if turn == TURNS:
            status |= {"DraftStatus": "Completed", "PackNumber": 2, "PickNumber": 13}
        yield json.dumps({"CurrentModule": "BotDraft", "Payload": json.dumps(status)}) + "\n"
        if turn < TURNS:
            info = {"EventName": "QuickDraft_TRK", "CardIds": [str(PICKS[turn])], "PackNumber": turn // PACK, "PickNumber": turn % PACK}
            yield f"[UnityCrossThreadLogger]==> BotDraftDraftPick {json.dumps({'id': 'x', 'request': json.dumps({'PickInfo': info})})}\n"


def play(lines):
    draft = Draft()
    for line in lines:
        draft.read(line)
    return draft.state(IDS)


class DraftTest(unittest.TestCase):
    def test_restores_picks_and_packs(self):
        picks, packs = [IDS[c] for c in PICKS], [[IDS[c] for c in pack] for pack in PACKS]
        for lines in (list(human()), list(bot())):
            state = play(lines)
            self.assertEqual((state["picks"], state["packs"]), (picks, packs))
            state = play(lines[:21])  # 11手目のパックが届いたところ
            self.assertEqual((state["picks"], state["packs"]), (picks[:10], packs[:11]))

    def test_starts_over_with_the_next_draft(self):
        for lines in ([*human("a"), next(human("b"))], [*bot(), next(bot())]):  # ボットが相手だと、次のドラフトも同じ名前
            self.assertEqual(play(lines)["picks"], [])

    def test_fills_missing_picks_at_the_end(self):
        lines = list(human())
        del lines[37], lines[11]  # 6手目と19手目に取ったカード
        self.assertEqual(play(lines[:20])["picks"].index(-1), 5)
        self.assertEqual(play(lines)["picks"], [IDS[c] for c in PICKS])

    def test_tells_why_it_cannot_follow(self):
        lines = list(human())
        self.assertEqual(play([]), {"problem": "waiting"})
        self.assertEqual(play(["DETAILED LOGS: DISABLED\n"]), {"problem": "logs"})
        self.assertEqual(play([lines[0].replace("1005", "9")]), {"problem": "other"})
        self.assertEqual(play([lines[0].replace("PackCards", "Cards")]), {"problem": "format"})
        self.assertEqual(play([lines[0], lines[1].replace("GrpIds", "Ids")]), {"problem": "format"})


class FollowTest(unittest.TestCase):
    def test_waits_for_whole_lines_and_reopens_a_new_log(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Player.log"
            lines = follow(path)
            self.assertIsNone(next(lines))
            path.write_text("a\nb", encoding="utf8")
            self.assertEqual([next(lines), next(lines)], ["a\n", None])
            with path.open("a", encoding="utf8") as file:
                file.write("c\n")
            self.assertEqual([next(lines), next(lines)], ["bc\n", None])
            path.rename(path.with_name("Player-prev.log"))
            path.write_text("d\n", encoding="utf8")
            self.assertEqual([next(lines), next(lines)], ["d\n", None])


if __name__ == "__main__":
    unittest.main()
