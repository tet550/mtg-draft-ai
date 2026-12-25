"""cards.txt の各カードのルール情報を Scryfall から取得し、ID順に cards.json へ保存する。"""
from collections import defaultdict
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DATA = Path(__file__).resolve().parents[1] / "data/trk"
# sds はパックに入るボーナスシート。
QUERY = {"q": "(set:trk or set:sds) lang:en", "unique": "prints", "include_variations": "true"}
REQUIRED = ("set", "collector_number", "rarity", "mana_cost", "cmc", "type_line", "oracle_text",
            "colors", "color_identity", "keywords")
OPTIONAL = ("power", "toughness", "loyalty", "produced_mana")


def search():
    url = "https://api.scryfall.com/cards/search?" + urlencode(QUERY)
    while url:
        request = Request(url, headers={"User-Agent": "mtg-draft-ai/1.0", "Accept": "application/json"})
        with urlopen(request, timeout=60) as response:
            page = json.load(response)
        yield from page["data"]
        url = page.get("next_page")
        time.sleep(0.2)


def normalize(name):
    # 17Lands の "All Good Things . . ." と Scryfall の "All Good Things..." を揃える。
    return "".join(name.split())


def number(card):
    digits = "".join(c for c in card["collector_number"] if c.isdigit())
    return int(digits), card["collector_number"]


def main():
    prints = defaultdict(list)
    for card in search():
        prints[normalize(card["name"])].append(card)
    lines = []
    for i, name in enumerate((DATA / "cards.txt").read_text(encoding="utf8").splitlines()):
        if normalize(name) not in prints:
            raise ValueError(f"Scryfall に見つかりません: {name}")
        # 特別版を避けるため、コレクター番号が最小の版を使う。
        card = min(prints[normalize(name)], key=number)
        record = {"id": i, "name": name} | {k: card[k] for k in REQUIRED}
        record |= {k: card[k] for k in OPTIONAL if k in card}
        lines.append(json.dumps(record, ensure_ascii=False))
    path = DATA / "cards.json"
    path.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf8", newline="\n")
    print(f"{len(lines)}枚, {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
