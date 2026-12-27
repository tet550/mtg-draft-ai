"""cards.txt の各カードのルール情報と画像の場所を Scryfall から取得し、ID順に cards.json と cards_ja.json へ保存する。"""
from collections import defaultdict
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from types_ja import translate

DATA = Path(__file__).resolve().parents[1] / "data/trk"
# sds はパックに入るボーナスシート。
QUERY = "(set:trk or set:sds) lang:"
REQUIRED = ("set", "collector_number", "rarity", "mana_cost", "cmc", "type_line", "oracle_text",
            "colors", "color_identity", "keywords")
OPTIONAL = ("power", "toughness", "loyalty", "produced_mana")
# Scryfall に日本語版がないカード。
# https://gatherer.wizards.com/TRK/ja-jp/226/all-good-things
MISSING_JA = {
    "All Good Things . . .": {
        "printed_name": "楽しいこともいつかは終わる",
        "printed_text": "（この英雄譚が出た際とあなたのドロー・ステップの後に、伝承カウンター１個を加える。IVの後に、生け贄に捧げる。）\n"
                        "I, II, III ― カード２枚を引く。その後、あなたの手札にあるカード１枚を追放する。\n"
                        "IV ― この英雄譚によって追放されているすべてのカードが共通のカード・タイプを持っているなら、１０点のライフを得る。",
    },
}
# 日本語版の誤りの補正。英語版のテキストに合わせる。
FIXES_JA = {
    "Drivnod, Carnage Dominus": {"{B}{B},": "{B/P}{B/P},", "総司令官キラ・ネリスの上に": "これの上に"},
    "Those Old Scientists": {"IIII ―": "III ―"},
}


def search(lang):
    """カード名ごとに、コレクター番号が最小の版を返す（特別版を避けるため）。"""
    prints = defaultdict(list)
    url = "https://api.scryfall.com/cards/search?" + urlencode(
        {"q": QUERY + lang, "unique": "prints", "include_variations": "true"})
    while url:
        request = Request(url, headers={"User-Agent": "card-data-fetch/1.0", "Accept": "application/json"})
        with urlopen(request, timeout=60) as response:
            page = json.load(response)
        for card in page["data"]:
            prints[normalize(card["name"])].append(card)
        url = page.get("next_page")
        time.sleep(0.5)  # 検索は1秒に2回まで（https://scryfall.com/docs/api/rate-limits）
    return {name: min(cards, key=number) for name, cards in prints.items()}


def normalize(name):
    # 17Lands の "All Good Things . . ." と Scryfall の "All Good Things..." を揃える。
    return "".join(name.split())


def number(card):
    digits = "".join(c for c in card["collector_number"] if c.isdigit())
    return int(digits), card["collector_number"]


def write(filename, records):
    path = DATA / filename
    lines = [json.dumps(record, ensure_ascii=False) for record in records]
    path.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf8", newline="\n")
    print(f"{filename}: {len(lines)}枚, {path.stat().st_size:,} bytes")


def main():
    english, japanese = search("en"), search("ja")
    records, records_ja = [], []
    for i, name in enumerate((DATA / "cards.txt").read_text(encoding="utf8").splitlines()):
        card = english[normalize(name)]
        records.append({"id": i, "name": name} | {k: card[k] for k in REQUIRED}
                       | {k: card[k] for k in OPTIONAL if k in card} | {"image": card["image_uris"]["display"]})
        card_ja = japanese.get(normalize(name)) or MISSING_JA[name]
        # 基本土地には日本語テキストがない。
        text = card_ja.get("printed_text", "") if card["type_line"].startswith("Basic Land") else card_ja["printed_text"]
        for wrong, right in FIXES_JA.get(name, {}).items():
            if wrong not in text:
                raise ValueError(f"補正対象が見つかりません。配布元で修正済みなら FIXES_JA から外してください: {name}")
            text = text.replace(wrong, right)
        # 画像は日本語版。まだないカードは英語版。
        scan = card_ja if card_ja.get("image_status") in ("highres_scan", "lowres") else card
        records_ja.append({"id": i, "name": card_ja["printed_name"], "type_line": translate(card["type_line"]),
                           "oracle_text": text, "image": scan["image_uris"]["display"]})
    write("cards.json", records)
    write("cards_ja.json", records_ja)


if __name__ == "__main__":
    main()
