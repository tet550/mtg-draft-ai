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
        ' tempoは別の乱数系列で両デッキの共通部分を同じ順に引く。各ターンで手札内の支払いマナ、'
        '追加パワー、呪文数の順に最大化。mana_spentは4Tまでの累計平均、multi_spellは4Tまでに'
        '同一ターンに2呪文以上を払える動きを選んだ割合。power_t3/t4は印刷パワーと一部の即時生成分の'
        '累積平均、power8_t4は8以上、positive_power_t2は2Tで正の値となる割合。攻撃可能な打点とは異なる。'
        '対象の必要な呪文も支払い可能なら使用。従来のpower指標では可変パワーは0。除去・加速・配備・追加ドローは無視。'
        ' attack_*は4T終了時の盤面で次の自ターンに追加呪文なしで総攻撃した際の最小貫通点、'
        'defend_*は独立に相手の総攻撃で防げる点。small=2/2、standard=2/2と3/3、large=4/4と3/3、'
        'wide=1/1が3体と2/2、air=飛行2/2と到達2/4、stall=3/3が2体と4/4と飛行2/2。'
        'defend_trampleは5/5トランプル、defend_menaceは3/3威迫。unopposedは無人時の打点。'
        'evasion_standardは飛行・威迫・トランプル・ブロック禁止等の有無による標準盤面での差。'
        'attackers_survivingとblockers_killedは標準盤面での生存攻撃者数と失う相手ブロッカー数。'
        '一部の常在強化・誘発のみ反映し、戦闘トリックは無視。各値は平均であり、実戦ダメージや勝率ではない。')
