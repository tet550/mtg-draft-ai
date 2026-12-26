"""ドラフトのサイトを組み立てる: web/ のファイル、計算（crates/draft-web を WebAssembly にしたもの）、カードと実際のデッキのデータを
1つのフォルダーに集める。使い方は docs/web.md を参照。

    python3 scripts/build_web.py            # target/web に出力
    python3 -m http.server -d target/web    # http://localhost:8000 で開く
"""

import argparse
import csv
import gzip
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
TABLES = 2000  # サイトに入れる卓の数。先頭の卓から入れる
STEP = 0.5  # 実際のデッキの推定勝率の分布の、1区間の幅（ポイント）


def build_engine(tables, out):
    """crates/draft-web を WebAssembly にする。"""
    env = dict(os.environ, BEST_DECK_TABLES=str(tables))
    command = ["cargo", "build", "--release", "--locked", "-p", "draft-web", "--target", TARGET,
               "--config", "profile.release.strip=true"]
    if subprocess.run(command, cwd=ROOT, env=env).returncode:
        raise SystemExit(f"WebAssembly をビルドできません。初回は先に「rustup target add {TARGET}」を実行してください")
    built = Path(env.get("CARGO_TARGET_DIR", ROOT / "target")) / TARGET / "release" / "draft_web.wasm"
    shutil.copyfile(built, out)


def card_rows(cards, japanese):
    """画面に出すカードの項目。並びはカードID。"""
    rows = []
    for card, ja in zip(cards, japanese, strict=True):
        kind = card["type_line"]
        land = "Land" in kind
        colors = card.get("produced_mana", []) if land else card["colors"]
        rows.append({
            "id": card["id"],
            "name": ja["name"],
            "en": card["name"],
            "cost": card["mana_cost"],
            "mv": int(card["cmc"]),
            "type": ja["type_line"],
            "kind": "basic" if "Basic" in kind else "land" if land else "creature" if "Creature" in kind else "other",
            "colors": "".join(c for c in deck_winrate.COLORS if c in colors),
            "text": ja["oracle_text"],
            "size": f'{card["power"]}/{card["toughness"]}' if card.get("power") is not None else "",
            "rarity": card["rarity"],
            "set": card["set"],
            "number": card["collector_number"],
        })
    return rows


def deck_spread(cards, model):
    """17Lands の利用者が使ったデッキの、推定勝率の分布。counts[k] は from + k × step からの区間のデッキの数。"""
    counts = Counter()
    with gzip.open(DATA / "decks.csv.gz", "rt", encoding="utf8", newline="") as f:
        for row in csv.DictReader(f):
            winrate = deck_winrate.evaluate([int(c) for c in row["cards"].split()], cards, model)[0]
            counts[int(winrate // STEP)] += 1
    low, high = min(counts), max(counts)
    return {"from": low * STEP, "step": STEP, "counts": [counts[k] for k in range(low, high + 1)]}


def main():
    parser = argparse.ArgumentParser(description="ドラフトのサイトを組み立てる")
    parser.add_argument("--out", type=Path, default=ROOT / "target" / "web", help="出力先のフォルダー（既定は target/web）")
    parser.add_argument("--tables", type=int, default=TABLES, help=f"入れる卓の数（既定は{TABLES}）")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cards, _, model = deck_winrate.load_model()
    japanese = json.loads((DATA / "cards_ja.json").read_text(encoding="utf8"))
    build_engine(args.tables, args.out / "draft.wasm")
    rows = ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in card_rows(cards, japanese))
    (args.out / "cards.json").write_text(f"[\n{rows}\n]\n", encoding="utf8")
    (args.out / "decks.json").write_text(json.dumps(deck_spread(cards, model)) + "\n", encoding="utf8")
    for path in sorted((ROOT / "web").iterdir()):
        shutil.copyfile(path, args.out / path.name)
    for path in sorted(args.out.iterdir()):
        print(f"{path.stat().st_size / 1000:8.1f} KB  {path}")


if __name__ == "__main__":
    main()
