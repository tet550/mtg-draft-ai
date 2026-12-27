"""ドラフトのサイトを組み立てる: web/ のファイル、計算（crates/draft-web を WebAssembly にしたもの）、カードと実際のデッキのデータを
1つのフォルダーに集める。使い方は docs/web.md を参照。

    python3 scripts/build_web.py            # target/web に出力
    python3 -m http.server -d target/web    # http://localhost:8000 で開く
    python3 scripts/build_web.py --images --out target/site    # カードの画像も入れる
"""

import argparse
import csv
import gzip
import hashlib
import html
import json
import os
import shutil
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import deck_winrate

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "trk"
TARGET = "wasm32-unknown-unknown"
TABLES = 2000  # サイトに入れる卓の数。先頭の卓から入れる
STEP = 0.5  # 実際のデッキの推定勝率の分布の、1区間の幅（ポイント）
MIN_DRAWN = 300  # 引いた枚数がこれ未満のカードは、誤差が大きいので勝率を出さない
LANGS = {"ja": "", "en": "-en"}  # 画面の言語と、画像のファイル名に付ける印


def build_engine(tables, out):
    """crates/draft-web を WebAssembly にする。"""
    env = dict(os.environ, BEST_DECK_TABLES=str(tables))
    command = ["cargo", "build", "--release", "--locked", "-p", "draft-web", "--target", TARGET,
               "--config", "profile.release.strip=true"]
    if subprocess.run(command, cwd=ROOT, env=env).returncode:
        raise SystemExit(f"WebAssembly をビルドできません。初回は先に「rustup target add {TARGET}」を実行してください")
    built = Path(env.get("CARGO_TARGET_DIR", ROOT / "target")) / TARGET / "release" / "draft_web.wasm"
    shutil.copyfile(built, out)


def winrates(cards):
    """カードを初手か通常のドローで引いた試合の勝率と、全試合の平均との差（ポイント）。並びはカードID。

    17Lands の GIH WR と同じ数え方で、2枚引けば2回と数える。基本土地と、引いた枚数が足りないカードは None。
    """
    games, drawn, won = Counter(), Counter(), Counter()
    with gzip.open(DATA / "games.csv.gz", "rt", encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            games[row["won"]] += 1
            seen = f'{row["hand"]} {row["drawn"]}'.split()
            drawn.update(seen)
            if row["won"] == "1":
                won.update(seen)
    average = games["1"] / games.total()
    keys = [str(card["id"]) for card in cards]
    known = [drawn[k] >= MIN_DRAWN and "Basic" not in card["type_line"] for k, card in zip(keys, cards)]
    return [round(100 * (won[k] / drawn[k] - average), 1) if ok else None for k, ok in zip(keys, known)]


def pick_odds():
    """パックにあったカードを17Lands の利用者が取った割合のオッズ（取った割合÷取らなかった割合）を、パックの中の手番ごとに。並びはカードID。

    画面のピック率は、パックの中をこの比に分けたもの。数の足りない手番は、その前の手番の値を使う。
    """
    result = []
    with (DATA / "pick_rates.csv").open(encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            odds = []
            for rate in [row[key] for key in row if key[0] == "p"]:
                if rate:
                    p = min(float(rate), 0.9999)  # 最後の手番は必ず取るので、割合が1になる
                    odds.append(round(p / (1 - p), 4))
                else:
                    odds.append(odds[-1])
            result.append(odds)
    return result


def card_rows(cards, japanese):
    """画面に出すカードの項目。並びはカードID。名前、タイプ、文面、画像は、日本語（ja）と英語（en）の両方を入れる。"""
    def texts(card):
        return {"name": card["name"], "type": card["type_line"], "text": card["oracle_text"], "image": card["image"]}

    rows = []
    for card, ja, win, odds in zip(cards, japanese, winrates(cards), pick_odds(), strict=True):
        kind = card["type_line"]
        land = "Land" in kind
        colors = card.get("produced_mana", []) if land else card["colors"]
        rows.append({
            "id": card["id"],
            "ja": texts(ja),
            "en": texts(card),
            "cost": card["mana_cost"],
            "mv": int(card["cmc"]),
            "kind": "basic" if "Basic" in kind else "land" if land else "creature" if "Creature" in kind else "other",
            "colors": "".join(c for c in deck_winrate.COLORS if c in colors),
            "size": f'{card["power"]}/{card["toughness"]}' if card.get("power") is not None else "",
            "rarity": card["rarity"],
            "set": card["set"],
            "number": card["collector_number"],
            "win": win,
            "odds": odds,
        })
    return rows


def bundle_images(rows, out, assets):
    """カードの画像を Scryfall から out に保存し、rows の画像の場所をそこに替える。

    英語版の画像は、assets（画像の SHA-256 と場所）にあれば、保存せずにその場所に替える。
    """
    def save(job):
        row, lang = job
        request = Request(row[lang]["image"], headers={"User-Agent": "card-image-fetch/1.0", "Accept": "image/webp"})
        with urlopen(request, timeout=60) as response:
            data = response.read()
        place = assets.get(hashlib.sha256(data).hexdigest()) if lang == "en" else None
        if place is None:
            path = out / f'{row["id"]}{LANGS[lang]}.webp'
            path.write_bytes(data)
            place = f"{out.name}/{path.name}"
        row[lang]["image"] = place

    out.mkdir(exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(save, [(row, lang) for row in rows for lang in LANGS]))


def deck_spread(cards, model):
    """17Lands の利用者が使ったデッキの、推定勝率の分布。counts[k] は from + k × step からの区間のデッキの数。"""
    counts = Counter()
    with gzip.open(DATA / "decks.csv.gz", "rt", encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            winrate = deck_winrate.evaluate([int(c) for c in row["cards"].split()], cards, model)[0]
            counts[int(winrate // STEP)] += 1
    low, high = min(counts), max(counts)
    return {"from": low * STEP, "step": STEP, "counts": [counts[k] for k in range(low, high + 1)]}


def address_tags(address, artifact):
    """ページが公開されるアドレスを伝えるタグ。シェアのリンクと、SNS でリンクに付く画像（web/card.png）の場所になる。"""
    if artifact:  # アーティファクトの中のファイルには、外から開けるアドレスがない
        return [f'<link rel="canonical" href="{html.escape(address)}">']
    folder = html.escape(address.rstrip("/") + "/")
    return [f'<link rel="canonical" href="{folder}">',
            f'<meta property="og:url" content="{folder}">',
            f'<meta property="og:image" content="{folder}card.png">']


def main():
    parser = argparse.ArgumentParser(description="ドラフトのサイトを組み立てる")
    parser.add_argument("--out", type=Path, default=ROOT / "target" / "web", help="出力先のフォルダー（既定は target/web）")
    parser.add_argument("--tables", type=int, default=TABLES, help=f"入れる卓の数（既定は{TABLES}）")
    parser.add_argument("--images", action="store_true",
                        help="カードの画像も入れる（日本語版と英語版で約46MB）。ほかのサイトの画像を表示できない場所に置くときに使う")
    parser.add_argument("--assets", type=Path, metavar="FILE",
                        help="カードの画像も入れるが、英語版は claude.ai のアーティファクトに追加した画像を使う。"
                             "FILE は、追加した画像の一覧（list_assets の結果の JSON）")
    parser.add_argument("--address", metavar="URL",
                        help="ページを公開するアドレス。シェアのリンクと、SNS でリンクに付く画像の場所に使う")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cards, _, model = deck_winrate.load_model()
    japanese = json.loads((DATA / "cards_ja.json").read_text(encoding="utf8"))
    build_engine(args.tables, args.out / "draft.wasm")
    rows = card_rows(cards, japanese)
    if args.images or args.assets:
        listed = json.loads(args.assets.read_text(encoding="utf8"))["assets"] if args.assets else []
        bundle_images(rows, args.out / "images", {asset["sha256"]: asset["url"] for asset in listed})
    lines = ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows)
    (args.out / "cards.json").write_text(f"[\n{lines}\n]\n", encoding="utf8")
    (args.out / "decks.json").write_text(json.dumps(deck_spread(cards, model)) + "\n", encoding="utf8")
    for path in sorted((ROOT / "web").iterdir()):
        shutil.copyfile(path, args.out / path.name)
    page = args.out / "index.html"
    text = page.read_text(encoding="utf8")
    if args.assets:  # アーティファクトの説明は、claude:search に書く決まり
        text = text.replace('name="description" property="og:description"', 'name="claude:search"')
    if args.address:
        text = text.replace("</head>", "\n".join([*address_tags(args.address, args.assets), "</head>"]))
    page.write_text(text, encoding="utf8")
    for path in sorted(args.out.iterdir()):
        size = sum(file.stat().st_size for file in (path.iterdir() if path.is_dir() else [path]))
        print(f"{size / 1000:8.1f} KB  {path}")


if __name__ == "__main__":
    main()
