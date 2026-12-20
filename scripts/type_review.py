"""Audit curated, color-specific TRK revisions against the 17Lands snapshot."""
import csv
from functools import lru_cache
from statistics import correlation
import archetypes as ar
from type_values import TABLE, POSTURES, DATA

PATH = DATA/'type_reviews.tsv'


def evidence(color,plan,name):
    g,w,u,v = ar.load()[1].get((color,plan,name),(0,)*4)
    if min(g,u)<500:
        return None
    _,games,wins = ar.load()[0][color,plan]
    return dict(gih_n=g,gnd_n=u,gih_pct=100*w/g,
                delta_pp=100*(w/g-wins/games),iwd_pp=100*(w/g-v/u))


@lru_cache(maxsize=1)
def load(path=PATH):
    out = {}
    with path.open(encoding='utf8') as f:
        for row in csv.DictReader(f,delimiter='\t'):
            c,k,n = row['color'],row['plan'],row['name']
            old = TABLE.get(n,{}).get(k)
            obs = evidence(c,k,n)
            reason = row['reason'].strip()
            if not old or not obs or not reason or (c,k,n) in out:
                raise ValueError(f'Unsupported review: {c} {k} {n}')
            sign = 1 if obs['iwd_pp']>0 else -1
            values = {p:float(row[p]) for p in POSTURES}
            changes = {sign*(values[p]-old[p]) for p in POSTURES}
            if (sign*obs['delta_pp']<2 or sign*obs['iwd_pp']<3 or
                    not changes <= {0,.5} or .5 not in changes or
                    not all(0<=v<=5 for v in values.values())):
                raise ValueError(f'Check direction, magnitude and support: {c} {k} {n}')
            out[c,k,n] = dict(values,reason=reason,**{x:round(y,2) for x,y in obs.items()})
    return out


def report():
    rows = load()
    lines = ['# TRK カード個別評価の補正記録', '',
        '[17Lands](https://www.17lands.com/public_datasets) PremierDraftCombined 2026-12-08 版（CC BY 4.0）から純正2色のPremierDraft 96,073試合を集計。元データは [archetypes.tsv](archetypes.tsv)。',
        '', '## 補正方針', '',
        '手札到達（GIH）と未到達（GND）が各500枚以上、GIH勝率と同色・同戦略の試合勝率の差が絶対値2ポイント以上、かつGIH勝率とGND勝率の差（IWD）が同方向に3ポイント以上の組から個別に選定。allは同色全体。色と戦略が一致した行だけを置換し、各値の変更幅は0.5以内。戦略行とallは重ねない。',
        '', '集計は延べ枚数。戦略間の重複、同じデッキの複数試合、使用者の差、引いた時期やゲーム長の影響を含む。タイプ別に試合を分類していないため、どの列を変えるかと理由はカード本文に基づく仮説。以下の相関も選定に使った標本内の確認で、将来の予測精度を保証しない。',
        '', '## 注目した差', '',
        '- Stray from History は青黒で上方、黒赤と白黒で下方。墓地回収のために盤面の展開を遅らせられるかで評価を分けた。',
        '- Set Phasers to . . . は白青と白赤で逆方向。攻撃生物だけを焼ける制約を重視した。',
        '- The Naked Time（魔の宇宙病）は赤緑の上陸でも下方。黒赤全体はGIH 1,305枚、IWD約+1.3ポイントのため維持。',
        '- Kobayashi Maru Scenario は純正2色全体でもGIH 147枚。色別の母数が足りず保留。コンボの成否は未測定。',
        '', '## 中速の値とGIH勝率のPearson相関', '',
        '各色・カード・戦略を1件として等重みで比較。GIHとGNDが各500枚以上の事前評価行すべてを含む。',
        '', '| 区分 | 件数 | 補正件数 | 事前 | 補正後 |','|---|---:|---:|---:|---:|']
    for specific,label in [(False,'色別all'),(True,'戦略別')]:
        data = []
        for (c,k,n) in ar.load()[1]:
            if (k!='all')!=specific or k not in TABLE[n]:
                continue
            obs = evidence(c,k,n)
            if obs:
                old = TABLE[n][k]
                data.append((old['balanced'],rows.get((c,k,n),old)['balanced'],obs['gih_pct']))
        x,y,z = zip(*data)
        count = sum((k!='all')==specific for c,k,n in rows)
        lines.append(f'| {label} | {len(data)} | {count} | {correlation(x,z):.3f} | {correlation(y,z):.3f} |')
    lines.extend(['', '## 変更一覧', '', '値は速攻・中速・消耗戦の順。差とIWDはパーセントポイント。', '',
        '| 色 | 戦略 | カード | GIH / GND | GIH勝率 | 集団との差 | IWD | 事前 → 補正後 | 判断理由 |',
        '|---|---|---|---:|---:|---:|---:|---|---|'])
    def triple(row):
        return '/'.join(f'{row[p]:g}' for p in POSTURES)
    for (c,k,n),r in rows.items():
        lines.append(f"| {c} | {k} | {n} | {r['gih_n']} / {r['gnd_n']} | {r['gih_pct']:.2f}% | "
                     f"{r['delta_pp']:+.2f} | {r['iwd_pp']:+.2f} | {triple(TABLE[n][k])} → {triple(r)} | {r['reason']} |")
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    PATH.with_suffix('.md').write_text(report(),encoding='utf8')
