"""Build exact threshold count histograms for every TRK suffix (NumPy)."""
import gzip
import hashlib
import json
import struct

import numpy as np

from import_trk import SHA256
from trk_cards import CACHE, NAMES, check_rarities
from trk_supply import DATA, PAIRS, drafts

STEPS, LEVELS, SLOTS = 42, 10, 23


def observations():
    raw = DATA.parent / 'raw/trk.csv.gz'
    with raw.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
            raise ValueError('TRK snapshot mismatch')
    with gzip.open(raw, 'rt', encoding='utf-8-sig', newline='') as stream:
        # Preserve multiplicity. The extra ID pads shorter packs with zeros.
        rows = (list(pack.elements()) + [len(NAMES)] * (t % 14)
                for packs in drafts(stream) for t, pack in enumerate(packs))
        return np.fromiter(rows, dtype=np.dtype((np.uint16, 14))).reshape(-1, STEPS, 14)


def grades():
    details = json.loads(CACHE.read_text(encoding='utf8'))
    check_rarities(details)
    plans = (DATA/'pick_model.txt').read_text().splitlines()[2:]
    scores = np.zeros((len(PAIRS), len(plans)+1, len(NAMES)+1), dtype=np.uint8)
    files = [(DATA/f).read_text(encoding='utf8').splitlines()
             for f in ('alsa.tsv', 'deck.tsv', 'pick_cards.txt')]
    for i, (name, alsa, deck, row) in enumerate(zip(NAMES, *files, strict=True)):
        card, _, _, colors, hybrid = alsa.split('\t')
        if card != name or deck.split('\t')[0] != name:
            raise ValueError('Card order mismatch')
        if details[name]['rarity'] not in ('common', 'uncommon') or deck.split('\t')[1] == 'land':
            continue
        _, _, _, base, *overrides = row.split()
        for p, (a, b) in enumerate(PAIRS):
            pair = (1 << a) | (1 << b)
            if int(colors) & ~pair and not (hybrid == '1' and int(colors) & pair):
                continue
            scores[p, :, i] = int(base[p], 16)
            for item in overrides:
                plan, values = item.split('=')
                scores[p, int(plan), i] = int(values[p], 16)
    if scores.max() > LEVELS:
        raise ValueError('Unexpected grade')
    return scores


def increments(values):
    """Adding first visit to an existing suffix must not reuse the wheel's best copy."""
    result = values.max(axis=2)
    for first in range(STEPS):
        if first % 14 < 6:
            second = np.partition(values[:, first], -2, axis=1)[:, -2]
            returned = result[:, first+8]
            result[:, first] = np.where(result[:, first] == returned, second, result[:, first])
    return result


def histograms(picks, levels=LEVELS):
    # Table index t excludes the current pick t. Cap counts, not scores.
    out = np.zeros((STEPS, levels, SLOTS+1), dtype='<u2')
    for q in range(1, levels+1):
        count = np.zeros(len(picks), dtype=np.uint8)
        for t in reversed(range(STEPS)):
            out[t, q-1] = np.bincount(np.minimum(count, SLOTS), minlength=SLOTS+1)
            count += picks[:, t] >= q
    return out


def export(packs):
    n = len(packs)
    if not 0 < n <= 65535:
        raise ValueError('Expected 1..65535 drafts')
    scores = grades()
    distinct, mapping = np.unique(scores.reshape(-1, scores.shape[-1]), axis=0, return_inverse=True)
    tables = np.stack([histograms(increments(g[packs])) for g in distinct])
    # Intern identical histograms across plans and turns. No probability rounding.
    rows, indices = np.unique(tables.reshape(-1, SLOTS+1), axis=0, return_inverse=True)
    if len(rows) > 65535 or len(distinct) > 255:
        raise ValueError('Too many distinct rows')
    header = struct.pack('<4sHBH', b'TRK1', n, len(distinct), len(rows))
    blob = (header + mapping.astype('u1').tobytes() + indices.astype('<u2').tobytes()
            + rows.astype('<u2').tobytes())
    (DATA/'empirical.bin').write_bytes(blob)
    print(n, 'drafts,', len(distinct), 'grade vectors,', len(rows), 'histograms,', len(blob), 'bytes')


if __name__ == '__main__':
    export(observations())
