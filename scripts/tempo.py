"""Batch adapter for the Rust turn-four simulator."""
import json
import os
import subprocess

from trk_cards import ROOT, NAMES

FIELDS = ('mana_spent', 'multi_spell', 'power_t3', 'power_t4', 'power8_t4', 'positive_power_t2')
SCENARIOS = ('small', 'standard', 'large', 'wide', 'air', 'stall')
COMBAT = tuple(f'{side}_{name}' for side in ('attack','defend') for name in SCENARIOS) + (
    'evasion_standard', 'attackers_surviving', 'blockers_killed', 'unopposed',
    'defend_trample', 'defend_menace')
IDS = {name: i for i, name in enumerate(NAMES)}


def simulate(decks, seed, trials, *, combat=False):
    if not 0 <= seed < 2**64 or not 0 < trials < 2**32:
        raise ValueError("Expected a u64 seed and positive u32 trial count")
    binary = ROOT / 'target/release' / ('draft-cli.exe' if os.name == 'nt' else 'draft-cli')
    lines = [' '.join(map(str, deck)) for deck in decks]
    if not binary.exists():
        raise ValueError('Build with cargo build --release --locked first')
    fields = FIELDS + COMBAT if combat else FIELDS
    width = len(fields)
    proc = subprocess.run([binary, 'trk-combat' if combat else 'trk-tempo', str(seed), str(trials)],
                          input=''.join(line + '\n' for line in lines), capture_output=True, text=True)
    if proc.returncode or len(proc.stdout.splitlines()) != len(lines):
        raise ValueError(f'Check release build and deck IDs. {proc.stderr.strip()}')
    result = []
    for line in proc.stdout.splitlines():
        values = json.loads(line)
        result.append({side: dict(zip(fields, values[i:i+width], strict=True))
                       for side, i in [('play', 0), ('draw', width)]})
    return result


def attach(state, seed, trials):
    from collections import Counter
    a, b = (Counter(state[k]['list']) for k in 'AB')
    common = sorted((a & b).elements())
    decks = [[IDS[n] for n in common + sorted(extra.elements())] for extra in (a-b, b-a)]
    for side, stats in zip('AB', simulate(decks, seed, trials, combat=True), strict=True):
        state[side]['tempo'] = stats
    state['scope'] += SCOPE


SCOPE = (
    ' 展開は各ターンの支払いマナ、追加パワー、呪文数の順に最大化。対象がなくても支払えれば使う。'
    'パワーは印刷値と一部の即時生成を合算し可変値は0。除去・加速・配備・追加ドローは無視。'
    '戦闘は4T終了時から次の自ターンに追加呪文なしで総攻撃する場合と、全員で守る場合を別々に試す。'
    '小型・標準・大型・横並び・飛行・膠着の6盤面で防御側が被害を最小化する。'
    '一部の常在強化・誘発のみ反映し、戦闘トリックは無視。')
