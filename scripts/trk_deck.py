"""Export TRK construction features in cards.txt order from cached MTGJSON."""
import json
import re

from trk_cards import CACHE, NAMES, ROOT


def features(card):
    if 'Land' in card['type']:
        return 'land', 0, ''
    kind = 'creature' if 'Creature' in card['type'] else 'spell'
    symbols = re.findall(r'{([^}]+)}', card['manaCost'])
    value = sum(int(s) if s.isdecimal() else int(s != 'X') for s in symbols)
    # TRK hybrid cards have only repeated hybrid symbols and generic mana.
    pips = ''.join(s for s in symbols if s in 'WUBRG')
    return kind, value, pips or '-'


if __name__ == '__main__':
    details = json.loads(CACHE.read_text(encoding='utf8'))
    with (ROOT / 'data/trk/deck.tsv').open('w', encoding='utf8', newline='') as out:
        for name in NAMES:
            kind, value, pips = features(details[name])
            print(name, kind, value, pips or '-', sep='\t', file=out)
