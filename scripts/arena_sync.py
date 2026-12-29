"""MTG Arena のドラフトを、サイト（リミテッド模試）の画面に同期する。使い方は docs/arena_sync.md を参照。

    python3 scripts/arena_sync.py
    python3 scripts/arena_sync.py --web web    # 手元で変えた画面を試す

Arena が書き出すログを読むだけで、Arena には何もしない。ログにはアカウントの情報も入っているので、画面に渡すのは
カードID、手番、ドラフトの名前だけにし、ログの行は表示も保存もしない。
"""

import argparse
import json
import mimetypes
import os
import re
import sqlite3
import threading
import time
import webbrowser
from collections import Counter
from contextlib import closing
from functools import cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

SITE = "https://tet550.github.io/mtg-draft-ai/"  # 画面、計算、データをここから読む。版がいつもそろい、手元で組み立てなくてよい
LOG = Path.home() / "Library/Logs/Wizards Of The Coast/MTGA/Player.log"
CARDS = Path.home() / "Library/Application Support/com.wizards.mtga/Downloads/Raw"
PORT = 8017
PACK, TURNS = 14, 42
WAIT = 0.2  # ログの続きを見に行く間隔（秒）


@cache
def published(name):
    """公開中のサイトのファイル。動いている間は、初めに読んだものを使い続ける。"""
    with urlopen(SITE + name, timeout=30) as response:
        return response.read()


def card_ids(cards):
    """Arena のカード番号 → カードID。cards はサイトの cards.json。番号と名前の対応は、Arena に付属のカードの表（SQLite）にある。"""
    path = max(CARDS.glob("Raw_CardDatabase_*.mtga"), key=os.path.getmtime, default=None)
    if not path:
        raise SystemExit(f"MTG Arena のカードの表が見つかりません: {CARDS}")

    def key(name):
        return re.sub(r"<[^>]+>|\W", "", name).casefold()

    ids = {key(card["en"]["name"]): card["id"] for card in cards}
    with closing(sqlite3.connect(f"file:{quote(str(path))}?mode=ro&immutable=1", uri=True)) as db:
        rows = db.execute("SELECT GrpId, Loc FROM Cards JOIN Localizations_enUS ON LocId = TitleId WHERE NOT IsToken")
        return {number: ids[key(name)] for number, name in rows if key(name) in ids}


class Draft:
    """ログの行から復元する、一番新しいドラフト。手番は0〜41、カードは Arena のカード番号。"""

    def __init__(self):
        self.begin(None, "waiting")

    def begin(self, name, problem=None):
        self.name, self.problem, self.packs, self.picks = name, problem, {}, {}

    def read(self, line):
        """ログの1行を読む。ドラフトに関係のない行は無視する。"""
        if line.startswith("DETAILED LOGS: DISABLED"):  # Arena の起動時に出る。この設定だと、ドラフトが記録されない
            self.begin(None, "logs")
        elif line.startswith("DETAILED LOGS: ENABLED") and self.problem == "logs":
            self.begin(None, "waiting")
        head, brace, body = line.partition("{")
        if not brace or "Draft" not in line:
            return
        try:
            self.event(head, json.loads(brace + body))
        except (ValueError, KeyError, TypeError, AttributeError):
            if "Draft.Notify" in head or "Pick" in head or '\\"DraftPack\\"' in body:
                self.problem = "format"  # Arena の更新で、ログの形が変わった

    def event(self, head, data):
        if "Draft.Notify" in head:  # 対人ドラフトのパックが届いた
            self.see(data["draftId"], data["SelfPack"] - 1, data["SelfPick"] - 1, data["PackCards"].split(","))
        elif "==> EventPlayerDraftMakePick" in head:  # 対人ドラフトで取った
            pick = json.loads(data["request"])
            self.take(pick["DraftId"], pick["Pack"] - 1, pick["Pick"] - 1, pick["GrpIds"])
        elif "==> BotDraftDraftPick" in head:  # ボットとのドラフトで取った
            pick = json.loads(data["request"])["PickInfo"]
            self.take(pick["EventName"], pick["PackNumber"], pick["PickNumber"], pick["CardIds"])
        elif not head and "DraftStatus" in data.get("Payload", ""):  # ボットとのドラフトの、今の状態
            now = json.loads(data["Payload"])
            if not now["PickedCards"]:
                self.begin(now["EventName"])  # 名前はイベントのものなので、続けて参加しても変わらない
            if now["DraftStatus"] == "PickNext":
                self.see(now["EventName"], now["PackNumber"], now["PickNumber"], now["DraftPack"])
            self.settle(now["PickedCards"])
        elif not head and data.get("CurrentModule") == "DeckSelect" and len(data["CardPool"]) == TURNS and self.packs:
            self.settle(data["CardPool"])  # 対人ドラフトを取り終わった

    def see(self, name, pack, pick, cards):
        if name != self.name:
            self.begin(name)
        self.problem = None
        self.packs[pack * PACK + pick] = [int(c) for c in cards]

    def take(self, name, pack, pick, cards):
        if name != self.name:
            self.begin(name)
        self.picks[pack * PACK + pick] = int(cards[0]) if len(cards) == 1 else None  # 1手に2枚取る形式は扱わない

    def settle(self, pool):
        """取ったカードの一覧に合わせる。ピックの記録がない手番や、記録と違うカードになった手番を、一覧の残りで埋める。"""
        rest = Counter(map(int, pool))
        for turn, card in list(self.picks.items()):
            if rest[card]:
                rest[card] -= 1
            else:
                del self.picks[turn]
        lost = [t for t in range(len(pool)) if t not in self.picks]
        lost.sort(key=lambda t: len(self.packs.get(t, pool)))  # 候補の少ない手番から、パックにあるカードで埋める
        for turn in lost[:rest.total()]:
            left = list(rest.elements())
            self.picks[turn] = next((c for c in left if c in self.packs.get(turn, left)), left[0])
            rest[self.picks[turn]] -= 1

    def state(self, ids):
        """画面に渡す状態。picks は手番順のカードIDで、記録のない手番は -1。packs は手番ごとのパックで、記録のない手番は空。"""
        turns = [*self.packs, *self.picks]
        if self.problem or not turns:
            return {"problem": self.problem or "waiting"}
        if not all(c in ids for c in [*self.picks.values(), *(c for pack in self.packs.values() for c in pack)]):
            return {"problem": "other"}
        last = max(turns)
        return {"name": self.name,
                "picks": [ids.get(self.picks.get(t), -1) for t in range(last + (last in self.picks))],
                "packs": [[ids[c] for c in self.packs.get(t, [])] for t in range(last + 1)]}


def follow(path):
    """ログの行を順に返し、追いつくたびに None を返す。Arena を起動し直すと、ログは新しいファイルになるので、開き直す。"""
    while True:
        try:
            file = path.open("rb")
        except FileNotFoundError:
            yield None
            continue
        with file:
            while True:
                at = file.tell()
                line = file.readline()
                if line.endswith(b"\n"):
                    yield line.decode("utf8", "replace")
                    continue
                file.seek(at)  # 書きかけの行は、書き終わってから読む
                yield None
                try:
                    now = path.stat()
                except FileNotFoundError:
                    continue
                if now.st_ino != os.fstat(file.fileno()).st_ino or now.st_size < at:
                    break


class Feed:
    """画面に伝える、最新の状態。"""

    def __init__(self):
        self.text, self.changed = None, threading.Condition()

    def publish(self, state):
        text = json.dumps(state, separators=(",", ":"))
        if text != self.text:
            with self.changed:
                self.text = text
                self.changed.notify_all()

    def after(self, text):
        """text から変わるのを待って返す。15秒変わらなければ、そのまま返す。"""
        with self.changed:
            self.changed.wait_for(lambda: self.text != text, timeout=15)
            return self.text


def handler(feed, web):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            name = urlsplit(self.path).path[1:] or "index.html"
            try:
                if self.headers["Host"] != f"localhost:{PORT}" or not re.fullmatch(r"[\w-][\w.-]*", name):
                    self.send_error(404)
                elif name == "arena":
                    self.stream()
                else:
                    self.file(name)
            except ConnectionError:  # ページが閉じられた
                self.close_connection = True

        def file(self, name):
            try:
                body = (web / name).read_bytes() if web and (web / name).is_file() else published(name)
            except OSError as error:
                self.send_error(getattr(error, "code", 502))
                return
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def stream(self):
            """状態を、変わるたびに送る（Server-Sent Events）。変わらない間も、ページが閉じられたと分かるように空の行を送る。"""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            sent = None
            while True:
                text = feed.after(sent)
                self.wfile.write(b":\n\n" if text == sent else f"data: {text}\n\n".encode())
                sent = text

        def log_message(self, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description="MTG Arena のドラフトを、サイトの画面に同期する")
    parser.add_argument("--log", type=Path, default=LOG, help="読むログ（既定は MTG Arena のもの）")
    parser.add_argument("--web", type=Path, help="画面のファイルを読むフォルダー。ここにないファイルは、公開中のサイトから読む")
    args = parser.parse_args()
    try:
        cards = json.loads(published("cards.json"))
    except OSError as error:
        raise SystemExit(f"公開中のサイトを読めません: {error}")
    ids = card_ids(cards)
    feed = Feed()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), handler(feed, args.web))
    except OSError as error:
        raise SystemExit(f"ポート{PORT}を開けません。同期がもう動いていないか、確かめてください: {error}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://localhost:{PORT}/#arena"
    print(f"{address} で同期しています。終わるときは Ctrl+C を押してください", flush=True)
    webbrowser.open(address)
    draft = Draft()
    before = args.log.with_name("Player-prev.log")  # ドラフトの途中で Arena を起動し直したときの、前半
    try:
        if before.exists():
            with before.open(encoding="utf8", errors="replace") as file:
                for line in file:
                    draft.read(line)
        for line in follow(args.log):
            if line is None:
                feed.publish(draft.state(ids))
                time.sleep(WAIT)
            else:
                draft.read(line)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
