"""サイトを組み立てる: web/ のファイル、計算（crates/draft-web を WebAssembly にしたもの）、カードと実際のデッキのデータを
1つのフォルダーに集める。使い方は docs/web.md を参照。

    python3 scripts/build_web.py            # target/web に出力
    python3 -m http.server -d target/web    # http://localhost:8000 で開く
"""

import argparse
import csv
import gzip
import html
import json
import os
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import deck_winrate

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "trk"
TARGET = "wasm32-unknown-unknown"
TABLES = 2000  # サイトに入れる卓の数と、シールドのプールの数。それぞれ先頭から入れる
POOLS = 1000  # 最高デッキとの差の分布を求める、シールドのプールの数
MIN_DRAWN = 300  # 引いた枚数がこれ未満のカードは、誤差が大きいので勝率を出さない


def build_engine(tables, out):
    """crates/draft-web を WebAssembly にする。"""
    env = dict(os.environ, BEST_DECK_TABLES=str(tables))
    command = ["cargo", "build", "--release", "--locked", "-p", "draft-web", "--target", TARGET,
               "--config", "profile.release.strip=true"]
    if subprocess.run(command, cwd=ROOT, env=env).returncode:
        raise SystemExit(f"WebAssembly をビルドできません。初回は先に「rustup target add {TARGET}」を実行してください")
    built = Path(env.get("CARGO_TARGET_DIR", ROOT / "target")) / TARGET / "release" / "draft_web.wasm"
    shutil.copyfile(built, out)


def edge(drawn, won, average):
    """引いた試合の勝率と、全試合の平均との差（ポイント）。引いた枚数が足りなければ None。"""
    return round(100 * (won / drawn - average), 1) if drawn >= MIN_DRAWN else None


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
    return [None if "Basic" in card["type_line"] else edge(drawn[k], won[k], average) for k, card in zip(keys, cards)]


def sealed_figures():
    """シールドでの、カードの勝率（winrates と同じ数え方）と採用率（プールにあった枚数のうち、最初のデッキに入れた割合。%）。

    並びはカードID。基本土地は None。
    """
    wins = losses = 0
    with gzip.open(DATA / "sealed.csv.gz", "rt", encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            wins += int(row["wins"])
            losses += int(row["losses"])
    figures = []
    with (DATA / "sealed_cards.csv").open(encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            pool, deck, drawn, won = [int(row[key]) for key in ("pool", "deck", "drawn", "won")]
            figures.append({"win": edge(drawn, won, wins / (wins + losses)), "rate": round(100 * deck / pool)} if pool else None)
    return figures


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
    figures = zip(cards, japanese, winrates(cards), pick_odds(), sealed_figures(), strict=True)
    for card, ja, win, odds, sealed in figures:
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
            "sealed": sealed,
        })
    return rows


def spread(values, step):
    """値の分布。counts[k] は from + k × step からの区間に入る値の数。"""
    counts = Counter(int(value // step) for value in values)
    low, high = min(counts), max(counts)
    return {"from": low * step, "step": step, "counts": [counts[k] for k in range(low, high + 1)]}


def deck_winrates(cards, model):
    """17Lands の利用者がドラフトで使ったデッキの推定勝率。"""
    with gzip.open(DATA / "decks.csv.gz", "rt", encoding="utf8", newline="") as f:
        return [deck_winrate.evaluate([int(c) for c in row["cards"].split()], cards, model)[0] for row in csv.DictReader(f)]


def sealed_gaps(pools):
    """シールドの先頭の pools 個のプールで、17Lands の利用者のデッキの推定勝率から、最高デッキの推定勝率を引いた差。"""
    command = ["cargo", "run", "--release", "--locked", "-p", "best-deck", "--bin", "sealed", "--", "--pools", str(pools)]
    result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, encoding="utf8")
    if result.returncode:
        raise SystemExit("シールドの最高デッキを求められません")
    return [float(row["player"]) - float(row["winrate"]) for row in csv.DictReader(result.stdout.splitlines())]


def address_tags(address):
    """ページが公開されるアドレスを伝えるタグ。シェアのリンクと、SNS でリンクに付く画像（web/card.png）の場所になる。"""
    folder = html.escape(address.rstrip("/") + "/")
    return (f'<link rel="canonical" href="{folder}">\n'
            f'<meta property="og:url" content="{folder}">\n'
            f'<meta property="og:image" content="{folder}card.png">\n')


def main():
    parser = argparse.ArgumentParser(description="サイトを組み立てる")
    parser.add_argument("--out", type=Path, default=ROOT / "target" / "web", help="出力先のフォルダー（既定は target/web）")
    parser.add_argument("--tables", type=int, default=TABLES, help=f"入れる卓の数と、シールドのプールの数（既定は{TABLES}）")
    parser.add_argument("--address", metavar="URL",
                        help="ページを公開するアドレス。シェアのリンクと、SNS でリンクに付く画像の場所に使う")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cards, _, model = deck_winrate.load_model()
    japanese = json.loads((DATA / "cards_ja.json").read_text(encoding="utf8"))
    build_engine(args.tables, args.out / "draft.wasm")
    rows = card_rows(cards, japanese)
    lines = ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows)
    (args.out / "cards.json").write_text(f"[\n{lines}\n]\n", encoding="utf8")
    decks = {"draft": spread(deck_winrates(cards, model), 0.5), "sealed": spread(sealed_gaps(min(args.tables, POOLS)), 1)}
    (args.out / "decks.json").write_text(json.dumps(decks) + "\n", encoding="utf8")
    for path in sorted((ROOT / "web").iterdir()):
        shutil.copyfile(path, args.out / path.name)
    if args.address:
        page = args.out / "index.html"
        text = page.read_text(encoding="utf8").replace("</head>", address_tags(args.address) + "</head>")
        page.write_text(text, encoding="utf8")
    for path in sorted(args.out.iterdir()):
        print(f"{path.stat().st_size / 1000:8.1f} KB  {path}")


if __name__ == "__main__":
    main()
