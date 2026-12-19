"""Cache the MTGJSON rules for TRK and the SDS bonus sheet locally."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'data/cache/trk_cards.json'
NAMES = (ROOT / 'data/trk/cards.txt').read_text(encoding='utf8').splitlines()


def normalize(name):
    return ''.join(c for c in name.casefold() if c.isalnum())


def build(cards):
    by_name = {}
    for card in cards:
        key = normalize(card["name"])
        by_name.setdefault(key, {k: card[k] for k in
                                  ('manaCost', 'type', 'text', 'power', 'toughness', 'loyalty', 'colors')
                                  if k in card})
    return {name: by_name[normalize(name)] for name in NAMES}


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
