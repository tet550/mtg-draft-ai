"""Build deterministic two-colour supply priors from the pinned TRK snapshot."""
import csv
import gzip
import hashlib
import itertools
import json
import math
from bisect import insort
from collections import Counter

from import_trk import SHA256
from trk_cards import CACHE, NAMES, ROOT, check_rarities

DATA = ROOT / 'data/trk'
PAIRS = list(itertools.combinations(range(5), 2))
LEVELS = (5, 25, 50, 75, 95)


def rankings():
    details = json.loads(CACHE.read_text(encoding='utf8'))
    check_rarities(details)
    ranks = [{} for _ in PAIRS]
    rows = [(DATA / f).read_text(encoding='utf8').splitlines()
            for f in ('alsa.tsv', 'pick_cards.txt', 'deck.tsv')]
    for i, (name, alsa, grades, deck) in enumerate(zip(NAMES, *rows, strict=True)):
        card, seen, _, colors, hybrid = alsa.split('\t')
        if card != name or deck.split('\t')[0] != name:
            raise ValueError('Card order mismatch')
        if details[name]['rarity'] not in ('common', 'uncommon') or deck.split('\t')[1] == 'land':
            continue
        mask = int(colors)
        for p, (a, b) in enumerate(PAIRS):
            pair = (1 << a) | (1 << b)
            if not mask & ~pair or (hybrid == '1' and mask & pair):
                ranks[p][i] = (-int(grades.split()[3][p], 16), float(seen), i)
    return ranks


def drafts(stream):
    reader = csv.reader(stream)
    header = next(reader)
    cols = [i for i, s in enumerate(header) if s.startswith('pack_card_')]
    if [header[i][10:] for i in cols] != NAMES:
        raise ValueError('Wrong pack dictionary')
    event, key, rnd, pos = map(header.index, ('event_type', 'draft_id', 'pack_number', 'pick_number'))
    rows = (r for r in reader if r[event] == 'PremierDraft')
    for _, group in itertools.groupby(rows, key=lambda r: r[key]):
        packs = [None] * 42
        for row in group:
            t = 14 * int(row[rnd]) + int(row[pos])
            if packs[t] is not None:
                raise ValueError('Duplicate pick')
            packs[t] = Counter({i: int(row[j]) for i, j in enumerate(cols) if row[j] != '0'})
        if any(not pack or pack.total() != 14 - t % 14 for t, pack in enumerate(packs)):
            continue
        if any(pack - packs[t-8] for t, pack in enumerate(packs) if t % 14 >= 8):
            continue
        yield packs


def selections(packs, rank):
    picks = []
    for t, pack in enumerate(packs):
        # The returning pack may contain at most original_count - 1 copies
        # of our earlier selection. A distinct second copy is still legal.
        old = picks[t-8] if t % 14 >= 8 else None
        blocked = old if old is not None and pack[old] == packs[t-8][old] == 1 else None
        picks.append(min((i for i in pack if i != blocked and i in rank),
                         key=rank.get, default=None))
    return picks


def tables(paths, rank):
    # Reverse scan: row t describes only t+1..41. Each kth copy increments
    # exactly one tail count; no artificial upper bound on duplicates.
    n = len(paths)
    counts = Counter()
    inventories = [[] for _ in paths]
    copies = [Counter() for _ in paths]
    rows = []
    for t in reversed(range(42)):
        costs = {key: round(1000 * math.log(n / freq)) for key, freq in counts.items()}
        totals = sorted(sum(costs[key] for _, key in items) for items in inventories)
        caps = [totals[(n-1)*q//100] for q in LEVELS]
        rows.append(' '.join(map(str, caps)) + ''.join(
            f' {i}:{costs[i,k]}' for i, k in sorted(costs)))
        for path, items, owned in zip(paths, inventories, copies):
            i = path[t]
            if i is not None:
                owned[i] += 1
                key = i, owned[i]
                counts[key] += 1
                insort(items, (rank[i], key))
                if len(items) > 23:
                    items.pop()
    return reversed(rows)


def main():
    raw = ROOT / 'data/raw/trk.csv.gz'
    with raw.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
            raise ValueError('TRK snapshot mismatch')
    ranks = rankings()
    histories = [[] for _ in PAIRS]
    seen = [Counter() for _ in range(42)]
    with gzip.open(raw, 'rt', encoding='utf-8-sig', newline='') as stream:
        for packs in drafts(stream):
            for counts, pack in zip(seen, packs):
                counts.update(pack.keys())
            for paths, rank in zip(histories, ranks):
                paths.append(selections(packs, rank))
    n = len(histories[0])
    if not n:
        raise ValueError('No complete drafts')
    print(n, 'complete drafts', flush=True)
    lines = [str(n)]
    for p, paths in enumerate(histories):
        lines.extend(tables(paths, ranks[p]))
        print('pair', p, flush=True)
    (DATA / 'supply.txt').write_text('\n'.join(lines)+'\n', encoding='ascii', newline='\n')
    # Independent of pick policy. Keep raw counts for offline diagnostics.
    (ROOT / 'data/cache/presentations.json').write_text(
        json.dumps(dict(drafts=n, seen=seen)), encoding='utf8')


if __name__ == '__main__':
    main()
