"""Batch adapter for the Rust turn-four simulator."""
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
    proc = subprocess.run([binary, 'trk-tempo', str(seed), str(trials)],
                          input=''.join(line + '\n' for line in lines), capture_output=True, text=True)
    if proc.returncode or len(proc.stdout.splitlines()) != len(lines):
        raise ValueError(f'Check release build and deck IDs. {proc.stderr.strip()}')
    result = []
    for line in proc.stdout.splitlines():
        values = json.loads(line)
        result.append({side: dict(zip(FIELDS, values[i:i+6], strict=True))
                       for side, i in [('play', 0), ('draw', 6)]})
    return result


def attach(state, seed, trials):
    from collections import Counter
    a, b = (Counter(state[k]['list']) for k in 'AB')
    common = sorted((a & b).elements())
    decks = [[IDS[n] for n in common + sorted(extra.elements())] for extra in (a-b, b-a)]
    for side, stats in zip('AB', simulate(decks, seed, trials), strict=True):
        state[side]['tempo'] = stats
    state['scope'] += (
        ' tempoは別の乱数系列で両デッキの共通部分を同じ順に引く。各ターンで手札内の支払いマナ、'
        '追加パワー、呪文数の順に最大化。mana_spentは4Tまでの累計平均、multi_spellは4Tまでに'
        '同一ターンに2呪文以上を払える動きを選んだ割合。power_t3/t4は印刷パワーと一部の即時生成分の'
        '累積平均、power8_t4は8以上、positive_power_t2は2Tで正の値となる割合。攻撃可能な打点とは異なる。'
        '対象の必要な呪文も支払い可能なら使用。可変パワーは0、除去・戦闘・加速・配備・追加ドローは無視。')
