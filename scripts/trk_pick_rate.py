"""Measure how often 17Lands Premier drafters take each TRK card when it is in the pack."""
import csv
import gzip
import hashlib

from import_trk import SHA256
from trk_cards import NAMES, ROOT

PICKS = 14
MIN_SEEN = 30


def aggregate(stream):
    reader = csv.reader(stream)
    header = next(reader)
    cols = [i for i, name in enumerate(header) if name.startswith('pack_card_')]
    if [header[i][10:] for i in cols] != NAMES:
        raise ValueError("Card dictionary mismatch")
    index = {name: i for i, name in enumerate(NAMES)}
    event, pick_no, pick, pick2 = map(header.index, ['event_type', 'pick_number', 'pick', 'pick_2'])
    seen = [[0]*PICKS for _ in NAMES]
    taken = [[0]*PICKS for _ in NAMES]
    expected = [0.0]*len(NAMES)
    rows = skipped = 0
    for row in reader:
        if row[event] != 'PremierDraft':
            continue
        pos = int(row[pick_no])
        pack = {k: int(row[j]) for k, j in enumerate(cols) if row[j] != '0'}
        chosen = index.get(row[pick])
        # Pick-two rows and rows whose pick is missing from the pack are not a single choice.
        if row[pick2] or chosen not in pack or not 0 <= pos < PICKS:
            skipped += 1
            continue
        size = sum(pack.values())
        for card, copies in pack.items():
            seen[card][pos] += 1
            expected[card] += copies/size
        taken[chosen][pos] += 1
        rows += 1
    print(f"{rows} picks, {skipped} rows skipped")
    return seen, taken, expected


def table(seen, taken, expected):
    head = ['name', 'seen', 'taken', 'rate', 'lift'] + [f'p{i+1}' for i in range(PICKS)]
    lines = ['\t'.join(head)]
    for i, name in enumerate(NAMES):
        s, t = sum(seen[i]), sum(taken[i])
        by_pick = [f'{t_/s_:.4f}' if s_ >= MIN_SEEN else '' for s_, t_ in zip(seen[i], taken[i])]
        lines.append('\t'.join([name, str(s), str(t), f'{t/s:.4f}', f'{t/expected[i]:.3f}', *by_pick]))
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    raw = ROOT / 'data/raw/trk.csv.gz'
    with raw.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
            raise SystemExit("TRK snapshot mismatch")
    with gzip.open(raw, 'rt', encoding='utf-8-sig', newline='') as stream:
        result = aggregate(stream)
    (ROOT/'data/trk/pick_rates.tsv').write_text(table(*result), encoding='utf8', newline='\n')
