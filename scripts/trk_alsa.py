"""Derive last-seen statistics from the same TRK snapshot as the pack bank."""
import csv
import gzip
import hashlib
import itertools
import json
from collections import Counter

from import_trk import SHA256
from trk_cards import CACHE, NAMES, ROOT


def last_seen(packs):
    # Seats see each of the eight boosters once, then six again.
    for first in range(8):
        returning = packs[first + 8] if first < 6 else Counter()
        if returning - packs[first]:
            raise ValueError("Wheel does not match the original pack")
        for card, count in (packs[first] - returning).items():
            yield card, first + 1, count
        for card, count in returning.items():
            yield card, first + 9, count


def aggregate(stream):
    reader = csv.reader(stream)
    header = next(reader)
    cols = [i for i, name in enumerate(header) if name.startswith('pack_card_')]
    if [header[i][10:] for i in cols] != NAMES:
        raise ValueError("Card dictionary mismatch")
    event, draft, rnd, pick = map(header.index, ['event_type', 'draft_id', 'pack_number', 'pick_number'])
    sums, counts = Counter(), Counter()
    valid = skipped = 0
    rows = (r for r in reader if r[event] == 'PremierDraft')
    for _, group in itertools.groupby(rows, key=lambda r: (r[draft], r[rnd])):
        packs = {}
        for row in group:
            pos = int(row[pick])
            packs[pos] = Counter({i: int(row[j]) for i, j in enumerate(cols) if row[j] != '0'})
        if len(packs) != 14 or any(packs[i].total() != 14-i for i in range(14)):
            skipped += 1
            continue
        for card, position, n in last_seen(packs):
            sums[card] += position*n
            counts[card] += n
        valid += 1
    print(f"{valid} rounds, {skipped} incomplete rounds skipped")
    return sums, counts


if __name__ == '__main__':
    raw = ROOT / 'data/raw/trk.csv.gz'
    with raw.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
            raise SystemExit("TRK snapshot mismatch")
    details = json.loads(CACHE.read_text(encoding='utf8'))
    with gzip.open(raw, 'rt', encoding='utf-8-sig', newline='') as stream:
        sums, counts = aggregate(stream)
    lines = []
    for i, name in enumerate(NAMES):
        info = details[name]
        mask = sum(1 << 'WUBRG'.index(c) for c in info['colors'])
        hybrid = int('/' in info.get('manaCost', ''))
        lines.append(f"{name}\t{sums[i]/counts[i]:.6f}\t{counts[i]}\t{mask}\t{hybrid}\n")
    (ROOT/'data/trk/alsa.tsv').write_text(''.join(lines), encoding='utf8', newline='\n')
