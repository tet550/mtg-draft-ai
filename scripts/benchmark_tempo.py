"""Compare TRK turn-four proxies against completed Premier Draft events."""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
from pathlib import Path
from math import comb

from trk_cards import NAMES, ROOT

SHA256 = 'adc19bf9aedd603b5e0d441788b8a3610445ba2616dd4003bc3f70fbdbae2841'


def extract(path):
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
            raise ValueError('Expected the 2026-12-08 TRK PremierDraftCombined game snapshot')
    basics = {NAMES.index(n) for n in ('Plains', 'Island', 'Swamp', 'Mountain', 'Forest')}
    kinds = (ROOT/'data/trk/deck.tsv').read_text(encoding='utf8').splitlines()
    lands = {i for i, line in enumerate(kinds) if line.split('\t')[1] == 'land'}
    events = defaultdict(list)
    with gzip.open(path, 'rt', encoding='utf-8-sig', newline='') as f:
        rows = csv.reader(f)
        h = next(rows)
        cols = [h.index('deck_' + n) for n in NAMES]
        event, draft, match, won, rank, main, splash, skill = map(h.index, [
            'event_type', 'draft_id', 'match_number', 'won', 'rank', 'main_colors',
            'splash_colors', 'user_game_win_rate_bucket'])
        for row in rows:
            if row[event] != 'PremierDraft':
                continue
            deck = tuple(i for i, c in enumerate(cols) if row[c] != '0' for _ in range(int(row[c])))
            events[row[draft]].append((int(row[match]), row[won] == 'True', deck, row[rank],
                                       row[main], row[splash], row[skill]))
    for games in events.values():
        games.sort()
        _, _, deck, rank, colors, splash, skill = games[0]
        w, n = sum(g[1] for g in games), len(games)
        if not (w == 7 and n <= 9 or w < 7 and n-w == 3):
            continue
        if [g[0] for g in games] != list(range(1, n+1)) or any(g[2] != deck for g in games):
            continue
        if len(deck) != 40 or len(colors) != 2 or splash or set(deck) & (lands-basics):
            continue
        if len(set(deck) & basics) == 2 and sum(i in basics for i in deck) == 17:
            yield (colors, rank, skill, w, n, deck)


def matched(rows):
    groups = defaultdict(lambda: ([], []))
    for i, (color, rank, skill, wins, _, _) in enumerate(rows):
        if rank and skill and float(skill) >= .35 and (wins == 7 or wins <= 2):
            groups[color, rank, skill][int(wins != 7)].append(i)
    return [pair for high, low in groups.values() for pair in zip(high, low)]


def t2_probability(deck, kinds, table):
    """Exact probability a creature is payable among eight cards on the play."""
    from collections import Counter
    from judge import BASICS, requirements
    lands = Counter(NAMES[i] for i in deck if NAMES[i] in BASICS)
    first, second = sorted(lands)
    colors = [BASICS[first], BASICS[second]]
    spells = []
    for i in deck:
        _, kind, mv, pips, _, flags = kinds[i]
        if kind != 'creature' or int(mv) > 2 or 'X' in flags:
            continue
        # For TRK hybrids (no regular pips), reconstruct both identical symbols.
        if table[i][4] == '1':
            mask = int(table[i][3])
            hybrid = '/'.join(c for b,c in enumerate('WUBRG') if mask & (1 << b))
            cost = ('{' + hybrid + '}')*2
        else:
            pips = pips.strip('-')
            cost = ''.join('{' + c + '}' for c in pips) + '{' + str(int(mv)-len(pips)) + '}'
        spells.append(requirements(cost, colors))
    total = 0
    for a in range(9):
        for b in range(9-a):
            live = sum(any(x <= a and y <= b for x,y in ways) for ways in spells)
            total += comb(lands[first],a)*comb(lands[second],b)*(comb(23,8-a-b)-comb(23-live,8-a-b))
    return total/comb(40,8)


def measure(rows, trials):
    from tempo import simulate, SCENARIOS
    table = [row.split('\t') for row in (ROOT/'data/trk/alsa.tsv').read_text(encoding='utf8').splitlines()]
    alsa = [float(row[1]) for row in table]
    kinds = (ROOT/'data/trk/deck.tsv').read_text(encoding='utf8').splitlines()
    kinds = [line.split('\t') for line in kinds]
    stats = simulate([r[-1] for r in rows], 42, trials, combat=True)
    for r, result in zip(rows, stats):
        for side in ('attack', 'defend'):
            result['play'][side+'_mean'] = sum(result['play'][side+'_'+name] for name in SCENARIOS)/len(SCENARIOS)
        play = result['play']
        play['attack_no_evasion'] = round(play['attack_standard']-play['evasion_standard'], 4)
        result['play']['negative_alsa'] = -sum(alsa[i] for i in r[-1] if kinds[i][1] != 'land')/23
        result['play']['t2_body'] = t2_probability(r[-1], kinds, table)
    return stats


def report(rows, stats):
    pairs = matched(rows)
    print('decks', len(rows), 'games', sum(r[4] for r in rows), 'pairs', len(pairs))
    for side in ('play', 'draw'):
        values = [s[side] for s in stats]
        after = [v['attack_standard'] for v in values]
        before = [round(v-q['evasion_standard'], 4) for v, q in zip(after, values)]
        changes = defaultdict(int)
        for a,b in pairs:
            old = (before[a] > before[b]) - (before[a] < before[b])
            new = (after[a] > after[b]) - (after[a] < after[b])
            changes[old,new] += 1
        print(side, 'standard hit mean without/with evasion',
              round(sum(before)/len(rows), 4), round(sum(after)/len(rows), 4),
              'pair transitions (-1 miss, 0 tie, 1 correct)', dict(changes))
    for key in stats[0]['play']:
        values = [s['play'][key] for s in stats]
        points = sum((values[a] > values[b]) + .5*(values[a] == values[b]) for a,b in pairs)
        # Within-color quintiles, pooled by observed games.
        groups = defaultdict(list)
        for i, row in enumerate(rows):
            groups[row[0]].append(i)
        rates = []
        for q in range(5):
            ids = []
            for group in groups.values():
                order = sorted(group, key=values.__getitem__)
                ids.extend(order[q*len(order)//5:(q+1)*len(order)//5])
            rates.append(round(100*sum(rows[i][3] for i in ids)/sum(rows[i][4] for i in ids), 2))
        print(key, points, rates)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--trials', type=int, default=10000)
    args = parser.parse_args()
    rows = list(extract(args.snapshot))
    for is_br in (False, True):
        print('BR development' if is_br else 'Non-BR evaluation')
        decks = [row for row in rows if (row[0] == 'BR') == is_br]
        report(decks, measure(decks, args.trials))
