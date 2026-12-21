"""Compare observed and simulated TRK wheels for the same opening and pick."""
from collections import Counter
import json
import os
from pathlib import Path
from statistics import correlation, mean
import subprocess
import sys

from benchmark_picks import extract
from trk_cards import NAMES, ROOT


def benchmark(drafts):
    rows, observed, opportunities = [], [], Counter()
    for steps in drafts.values():
        for i in (0, 14, 28):
            pack, pick, *_ = steps[i]
            remaining = Counter(pack)
            remaining[pick] -= 1
            wheel = steps[i + 8][0]
            if len(pack) != 14 or len(wheel) != 6 or not Counter(wheel) <= remaining:
                raise ValueError('Invalid wheel')
            opportunities.update(remaining)
            rows.append(' '.join(map(str, [i // 14, pick, *pack])))
            observed.append(wheel)
    binary = ROOT / 'target/release' / ('draft-cli.exe' if os.name == 'nt' else 'draft-cli')
    result = subprocess.run([binary, 'trk-wheel'], input='\n'.join(rows)+'\n',
                            text=True, stdout=subprocess.PIPE, check=True)
    simulated = [json.loads(line) for line in result.stdout.splitlines()]
    if len(simulated) != 32 * len(rows):
        raise ValueError('Unexpected sample count')
    table = (ROOT / 'data/trk/alsa.tsv').read_text(encoding='utf8').splitlines()
    masks = [int(row.split()[-2]) for row in table]
    hybrid = [row.split()[-1] == '1' for row in table]
    mono = {i for i, mask in enumerate(masks) if mask.bit_count() == 1}
    groups = {
        'mono': mono,
        'gold': {i for i, mask in enumerate(masks) if mask.bit_count() == 2 and not hybrid[i]},
        'hybrid': {i for i, flag in enumerate(hybrid) if flag},
        "L'Rell": {NAMES.index("L'Rell, Fierce Visionary")},
        'ALSA<3': {i for i, row in enumerate(table) if float(row.split('\t')[1]) < 3},
    }
    ids = [i for i, n in opportunities.items() if n >= 100]
    rates = []
    for label, packs, repeats in [('human', observed, 1), ('bot', simulated, 32)]:
        counts = Counter(i for pack in packs for i in pack)
        rates.append([counts[i] / (repeats * opportunities[i]) for i in ids])
        print(label, len(packs))
        for key, group in groups.items():
            rate = sum(counts[i] for i in group) / (repeats * sum(opportunities[i] for i in group))
            print(key, f'{rate:.2%}')
        same = [max(Counter(masks[i] for i in pack if i in mono).values(), default=0) >= 3
                for pack in packs]
        print('3+ same color', f'{mean(same):.2%}')
    print(len(ids), 'cards', 'r', round(correlation(*rates), 4),
          'MAE', f'{mean(abs(x-y) for x, y in zip(*rates)):.2%}')


if __name__ == '__main__':
    benchmark(extract(Path(sys.argv[1])))
