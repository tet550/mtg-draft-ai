"""Cache the MTGJSON rules for TRK and the SDS bonus sheet locally."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'data/cache/trk_cards.json'
NAMES = (ROOT / 'data/trk/cards.txt').read_text(encoding='utf8').splitlines()


def normalize(name):
    return ''.join(c for c in name.casefold() if c.isalnum())


RARITIES = {"common", "uncommon", "rare", "mythic"}


def check_rarities(details):
    for name in NAMES:
        if details.get(name, {}).get("rarity") not in RARITIES:
            raise ValueError(f"Missing or invalid rarity for {name}. Run python3 scripts/trk_cards.py")


def build(cards):
    by_name = {}
    # For TRK/SDS prefer base collector numbers over alternate treatments.
    for card in sorted(cards, key=lambda c: int(c["number"]) if c["number"].isdigit() else float("inf")):
        key = normalize(card["name"])
        by_name.setdefault(key, {k: card[k] for k in
                                  ('manaCost', 'type', 'text', 'power', 'toughness', 'loyalty', 'colors', 'rarity')
                                  if k in card})
    result = {name: by_name[normalize(name)] for name in NAMES}
    check_rarities(result)
    return result


if __name__ == '__main__':
    cards = []
    for code in ('TRK', 'SDS'):
        raw = subprocess.check_output(["curl", "-fsSL", "--max-time", "60", "--retry", "2",
                                       f"https://mtgjson.com/api/v5/{code}.json"])
        cards.extend(json.loads(raw)["data"]["cards"])
    result = build(cards)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(result, ensure_ascii=False), encoding='utf8')
    print(f'{len(result)} cards -> {CACHE}')
