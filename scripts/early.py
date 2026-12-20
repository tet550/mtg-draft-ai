"""Exact basic-land probabilities for TRK, one response per turn, no mulligans."""
from functools import lru_cache
from math import comb
from trk_cards import ROOT

DATA = ROOT/'data/trk'
BASICS = dict(zip(('Plains','Island','Swamp','Mountain','Forest'), 'WUBRG'))
SPELLS = {row[0]:row[1:] for row in
          (s.split('\t') for s in (DATA/'deck.tsv').read_text(encoding='utf8').splitlines())}
HYBRIDS = {n:int(m) for n,_,_,m,h in
           (s.split('\t') for s in (DATA/'alsa.tsv').read_text(encoding='utf8').splitlines()) if h=='1'}

# A nonartifact MV2 2/2 with no protection. Count the mana window for an
# attacking target or a spell on the stack, not whether the opponent offers it.
ANSWERS = {
    '70,000 Light-Years from Home', "Bat'leth", 'Consider the Prime Directive',
    'De-evolve', 'Eject the Warp Core', 'Encounter the Unknown', 'Energize',
    'Highly Illogical', 'Impossible Choice', 'Malfunctioning Holodeck',
    'Planetary Bombardment', 'Plasma Cascade', 'Resistance Is Futile',
    'Set Phasers to . . .', "Subcommander T'Pol", 'The Wrath of Khan',
    'Transporter Malfunction', 'Type-2 Phaser', 'Locutus, the One Who Speaks',
}
# Discard ability, attacking creature discount, X=1 respectively.
ALTERNATE = {'Armus, Skin of Evil':(3,'B'), 'Guidance Failure':(3,'U'),
             'Khaaaaaaaaaaaannn!':(2,'R')}
TOKENS = {'Boarding Action', 'Adversary by Algorithm'}
EXCLUDED = {'Storied Veteran', 'Troubling Tribbles'}

LABELS = dict(t2_interaction='T2に妨害を支払える確率', t3_interaction='T3に妨害を支払える確率',
              t2_response='T2にブロック可能な生物か妨害を使える確率',
              t2_then_t3_response='T2とT3に別々のカードで対応できる確率')
SCOPE = (' 序盤対応は無作為初手からの厳密な支払い可能率。非アーティファクトの2マナ2/2を想定し、'
         '妨害は対象・打ち消しの機会を仮定。生物はブロック可能なものと一部トークン生成。'
         '相打ちや生存は保証しない。T2とT3の連続対応は別のカードを使う。')


def _masks(deck, colors, a, b):
    answers = bodies = 0
    for i,n in enumerate(deck):
        kind, mv, pips, _, flags = SPELLS[n]
        cost, need = ALTERNATE.get(n, (int(mv), pips))
        if cost > a+b or ('X' in flags and n not in ALTERNATE):
            continue
        if n in HYBRIDS:
            if sum(num for col,num in zip(colors,(a,b)) if HYBRIDS[n] & (1 << 'WUBRG'.index(col))) < 2:
                continue
        elif any(need.count(c) > dict(zip(colors,(a,b))).get(c,0) for c in set(need)-{'-'}):
            continue
        if n in ANSWERS or n in ALTERNATE:
            answers |= 1 << i
        if (kind == 'creature' and n not in EXCLUDED and n not in ALTERNATE) or n in TOKENS:
            bodies |= 1 << i
    return answers, answers | bodies


def _no_chain(size, k, follow, draw_spell):
    """Count hands with no legal T2 -> T3 pair, including a possible extra spell draw.

    follow maps each eligible T2 copy (one bit) to all payable T3 copies,
    including itself. Choose the exact subset of T2 cards in hand. A subset
    with a legal pair already succeeds. Count fillers outside both masks.
    """
    first = sum(follow)
    def visit(rest, used, banned, left):
        available = size - (first | banned).bit_count()
        ways = comb(available, left)
        if draw_spell:
            ways *= size - banned.bit_count() - left
        while rest and left:
            bit = rest & -rest
            rest -= bit
            if not (bit & banned or follow[bit] & used):
                ways += visit(rest, used | bit, banned | follow[bit], left-1)
        return ways
    return visit(first, 0, 0, k)


def probabilities(deck):
    lands = sorted(set(deck) & BASICS.keys())
    if deck.total()!=40 or not 1 <= len(lands) <= 2 or any(
            SPELLS[n][0]=='land' and n not in BASICS for n in deck):
        raise ValueError('Expected 40 cards with one or two basic land types')
    counts = [deck[n] for n in lands]+[0]
    spells = [n for n in deck.elements() if n not in BASICS]
    size = len(spells)
    colors = [BASICS[n] for n in lands]
    masks = {(a,b): _masks(spells,colors,a,b)
             for a in range(4) for b in range(4-a)}

    @lru_cache(None)
    def sources(x,y,t):
        total = min(t,x+y)
        return [(a,total-a) for a in range(max(0,total-y),min(total,x)+1)]

    def one_turn(h,t,index):
        hits = 0
        for a in range(min(h,counts[0])+1):
            for b in range(min(h-a,counts[1])+1):
                live = 0
                for src in sources(a,b,t):
                    live |= masks[src][index]
                k = h-a-b
                hits += comb(counts[0],a)*comb(counts[1],b)*(comb(size,k)-comb(size-live.bit_count(),k))
        return hits/comb(40,h)

    @lru_cache(None)
    def misses(a,b,da,db,k):
        follow = {}
        for x,y in sources(a,b,2):
            second = 0
            for u,v in sources(a+da,b+db,3):
                if u>=x and v>=y and u+v<=x+y+1:
                    second |= masks[u,v][1]
            first = masks[x,y][1]
            while first:
                bit = first & -first
                follow[bit] = follow.get(bit,0) | second
                first -= bit
        return _no_chain(size,k,follow,not (da or db))

    def sequence(h):
        failures = 0
        for a in range(min(h,counts[0])+1):
            for b in range(min(h-a,counts[1])+1):
                k = h-a-b
                if k>size:
                    continue
                count = 0
                for da,db,n in [(1,0,counts[0]-a),(0,1,counts[1]-b),(0,0,1)]:
                    if n:
                        count += n*misses(min(a,3),min(b,3),da,db,k)
                failures += comb(counts[0],a)*comb(counts[1],b)*count
        return 1-failures/(comb(40,h)*(40-h))

    return {side:dict(t2_interaction=one_turn(h,2,0), t3_interaction=one_turn(h+1,3,0),
                      t2_response=one_turn(h,2,1), t2_then_t3_response=sequence(h))
            for side,h in [('play',8),('draw',9)]}
