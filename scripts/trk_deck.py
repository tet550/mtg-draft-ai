"""Export TRK construction features in cards.txt order from cached MTGJSON."""
import json
import re

from trk_cards import CACHE, NAMES, ROOT


# Immediate token power only. For modal spells choose the token mode.
TOKEN_POWER = {
    'Boarding Action': 2, 'Adversary by Algorithm': 3, 'Assembly Specialist': 1,
    'Captain Jonathan Archer': 1, 'Captain James T. Kirk': 1, 'Make It So': 1,
    'Holo-Engineer': 3,
}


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
            card = details[name]
            power = card.get('power', '0') if kind == 'creature' else '0'
            power = (int(power) if power.isdigit() else 0) + TOKEN_POWER.get(name, 0)
            flags = ('L' if 'Legendary' in card['type'] else '') + ('X' if 'X' in card.get('manaCost', '') else '')
            print(name, kind, value, pips or '-', power, flags or '-', sep='\t', file=out)

    # Only unconditional keyword lines on actual creatures. In particular,
    # station rewards and "gains flying" in rules text are not printed flying.
    keywords = {'flying':'F', 'reach':'R', 'trample':'T', 'menace':'M',
                'deathtouch':'D', 'first strike':'S', 'double strike':'X', 'defender':'V'}
    with (ROOT/'data/trk/combat.tsv').open('w', encoding='utf8', newline='') as out:
        for name in NAMES:
            card = details[name]
            creature = 'Creature' in card['type']
            flags = ''
            if creature:
                flags = 'A' if 'Artifact' in card['type'] else ''
                for line in card.get('text','').lower().splitlines():
                    for word in line.split(' (')[0].split(', '):
                        flags += keywords.get(word, '')
                if name in ('Storied Veteran', 'Troubling Tribbles'):
                    flags += 'B'
                if name == 'Pet Sehlat':
                    flags += 'P'
            print(name, card.get('toughness','0') if creature else '-',
                  TOKEN_POWER.get(name, 0), flags or '-', sep='\t', file=out)

    (ROOT/'data/trk/artifacts.txt').write_text(
        ''.join(n+'\n' for n in NAMES if 'Artifact' in details[n]['type']),
        encoding='utf8', newline='\n')
