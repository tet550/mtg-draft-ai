"""Replay human ContenderDraft decisions, never feeding back a recommendation."""
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
from import_trk import SHA256
from trk_cards import NAMES, ROOT


def extract(path):
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA256:
            raise ValueError('Expected TRK PremierDraftCombined draft snapshot')
    drafts = defaultdict(dict)
    with gzip.open(path,'rt',encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        h = next(reader)
        cols = [h.index('pack_card_'+n) for n in NAMES]
        for row in reader:
            if row[1]!='ContenderDraft':
                continue
            pack = [i for i,k in enumerate(cols) if row[k]!='0' for _ in range(int(row[k]))]
            drafts[row[2]][int(row[7])*14+int(row[8])] = (pack,NAMES.index(row[9]),row[11],row[5],row[6])
    return drafts


def replay(drafts):
    binary = ROOT/'target/release'/('draft-cli.exe' if os.name=='nt' else 'draft-cli')
    for index,steps in enumerate(drafts.values()):
        pool,lines = [],[]
        if set(steps)!=set(range(42)):
            raise ValueError('Missing pick')
        for step in range(42):
            pack,human,*_ = steps[step]
            if human not in pack or len(pack)!=14-step%14:
                raise ValueError('Invalid observation')
            lines.append(' '.join(map(str,pool))+' | '+' '.join(map(str,pack)))
            pool.append(human)
        proc = subprocess.run([binary,'trk-compare-pick',str(42+index),'8'],
                              input='\n'.join(lines)+'\n',text=True,capture_output=True,check=True)
        yield [json.loads(line) for line in proc.stdout.splitlines()]


def baseline(pack, weights, human):
    totals = Counter()
    for card, weight in zip(pack, weights, strict=True):
        totals[card] += weight
    return max(totals, key=totals.get), totals[human] / totals.total()


def report(drafts, replies):
    from archetypes import cards
    info = cards()
    groups = defaultdict(Counter)
    colors = defaultdict(Counter)
    example = []
    for steps, results in zip(drafts.values(), replies, strict=True):
        show = steps[0][3] == '7' and not example
        for i, r in zip(range(42), results, strict=True):
            pack, h, main, wins, _ = steps[i]
            if len(set(pack)) < 2:
                continue
            a, pa = baseline(pack, r['alsa'], h)
            b, pb = baseline(pack, r['color'], h)
            o, s = r['original'], r['shrink']
            labels = ['全体', f'Pack {1+i//14}']
            if i == 0:
                labels.append('P1P1')
                def is_br(card):
                    c = info[NAMES[card]]
                    return c['kind'] != 'land' and c['color'] in ('B', 'R', 'BR', 'RB')

                if is_br(s) != is_br(b):
                    labels.append('P1P1 縮小のみ黒・赤・黒赤' if is_br(s) else 'P1P1 ＋色のみ黒・赤・黒赤')
                for label, card in zip(['人間','ALSA＋色','従来','縮小'],[h,b,o,s]):
                    c = info[NAMES[card]]
                    colors[label][c['color'] if c['kind'] != 'land' else '土地'] += 1
            if wins == '7':
                labels.append('7勝')
            if main and float(main) == 1:
                labels.append('本人が常にメイン採用')
            if max(r['values']) - min(r['values']) < 1e-12:
                labels.append('縮小の全候補が同点')
            else:
                labels.append('縮小に点差あり')
            for label in labels:
                groups[label].update(n=1, alsa=pa, color=pb, top=a==h, mode=b==h,
                                     original=o==h, shrink=s==h, diff=b!=s,
                                     base=b!=s and h==b, maxbot=b!=s and h==s)
            if show:
                example.append(f'| P{i//14+1}P{i%14+1} | {NAMES[h]} | {NAMES[b]} | {NAMES[s]} |')
    print('# TRK 実ピック比較\n')
    print('17Lands TRK PremierDraftCombined（CC BY 4.0）の ContenderDraft を再集計。'
          '各手で本人の取得履歴と提示パックを使用。異なる候補が2種類以上ある手のみ。'
          '同名の重みは合算し、最頻候補の同率時はID順。最大化は各ドラフトで seed 42＋収録順（0始まり）、8サンプル。\n')
    print('## 本人との一致率とBot間の相違率\n')
    print('| 範囲 | 手数 | ALSA抽選期待 | ＋色抽選期待 | ALSA最頻 | ＋色最頻 | 従来最大化 | 縮小最大化 | ＋色最頻と縮小の相違率 |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    for label, g in groups.items():
        print('|', label, '|', g['n'], '|', ' | '.join(f"{g[k]/g['n']:.2%}" for k in
              'alsa color top mode original shrink diff'.split()), '|')
    print('\n## ＋色最頻と縮小が分かれた手での本人の選択\n')
    print('| 範囲 | 手数 | ＋色最頻 | 縮小 | その他 |')
    print('|---|---:|---:|---:|---:|')
    for label, g in groups.items():
        print('|', label, '|', g['diff'], '|', g['base'], '|', g['maxbot'], '|',
              g['diff']-g['base']-g['maxbot'], '|')
    print('\n## P1P1 の色別選択数（土地はその他）\n')
    print('| 選択者 | 白 | 青 | 黒 | 赤 | 緑 | 黒赤2色 | その他 |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|')
    for label, counts in colors.items():
        mono = [counts[c] for c in 'WUBRG']
        mono.append(counts['BR'] + counts['RB'])
        print('|',label,'|',' | '.join(map(str,mono)),'|',counts.total()-sum(mono),'|')
    print('\n## 収録順で最初の7勝例\n')
    print('本人の選択との一致は模倣の指標。別の選択をした場合の勝敗は不明。\n')
    print('| 手順 | 本人 | ALSA＋色最頻 | 縮小最大化 |\n|---|---|---|---|')
    print(*example, sep='\n')


if __name__ == '__main__':
    import sys
    data = extract(Path(sys.argv[1]))
    report(data, replay(data))
