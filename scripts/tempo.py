"""Batch adapter for the Rust turn-four mana simulator (curve gate)."""
import json
import os
import subprocess

from trk_cards import ROOT, NAMES

FIELDS = ('mana_spent', 'multi_spell', 'power_t3', 'power_t4', 'power8_t4', 'positive_power_t2')
IDS = {name: i for i, name in enumerate(NAMES)}


def simulate(decks, seed, trials):
    if not 0 <= seed < 2**64 or not 0 < trials < 2**32:
        raise ValueError("Expected a u64 seed and positive u32 trial count")
    binary = ROOT / 'target/release' / ('draft-cli.exe' if os.name == 'nt' else 'draft-cli')
    lines = [' '.join(map(str, deck)) for deck in decks]
    if not binary.exists():
        raise ValueError('Build with cargo build --release --locked first')
    width = len(FIELDS)
    proc = subprocess.run([binary, 'trk-tempo', str(seed), str(trials)],
                          input=''.join(line + '\n' for line in lines), capture_output=True, text=True)
    if proc.returncode or len(proc.stdout.splitlines()) != len(lines):
        raise ValueError(f'Check release build and deck IDs. {proc.stderr.strip()}')
    result = []
    for line in proc.stdout.splitlines():
        values = json.loads(line)
        result.append({side: dict(zip(FIELDS, values[i:i+width], strict=True))
                       for side, i in [('play', 0), ('draw', width)]})
    return result

