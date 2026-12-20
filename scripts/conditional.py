"""Static TRK priors and LLM-only interaction review."""
import argparse
import csv
import json

from card_value import DATA, KINDS, TABLE

VERSION = 'TRK-llm-v1'
LABELS = dict(
    land_names='異なる土地名の数。実際に並ぶ時期と色を確認',
    ship_support='配備を担う生物、攻撃・防御と他の宇宙船とのタップ競合',
    artifact_body='アーティファクト生物とその生成源', modal='モード選択源',
    fodder='生け贄候補の生成源。対象制限を確認', extra_land='追加の土地を出す手段',
    counter_source='+1/+1カウンター供給源', noncreature='非生物呪文。設置後に使える枚数を確認',
    leave_grave='墓地を離れる手段', pressure='印刷パワー3以上の生物',
    etb_body='戦場に出た時の能力を持つ生物', types='ボーグ以外の生物の種族数',
    token='トークン生成源。置換による用途の変化も確認', creature='生物カード数',
    copies='他の同名カード', maru='敗北誘発前の譲渡・明滅・生け贄、または敗北誘発の打ち消し',
    rules='コバヤシマルとの組。譲渡のタイミングを確認',
    mountain_curve='基本山と第II章で展開できる生物を確認',
    ramp='マナ加速候補', artifact='アーティファクト呪文', draw='追加ドロー源',
    ships='宇宙船の枚数')
LEVELS = ('floor','base','ceiling')


def load():
    result = {}
    with (DATA/'prior/conditional.tsv').open(encoding='utf8') as stream:
        for row in csv.DictReader(stream,delimiter='\t'):
            name = row['name']
            lo,hi = int(row['standard']),int(row['strong'])
            a,b,c = [float(row[k]) for k in LEVELS]
            if (name in result or KINDS.get(name) not in ('spell','creature')
                    or row['condition'] not in LABELS or not 0 < lo <= hi
                    or not 0 <= a <= b <= c <= 5):
                raise ValueError(f'Invalid conditional prior: {name}')
            result[name] = dict(condition=row['condition'],standard=lo,strong=hi,
                                floor=a,base=b,ceiling=c)
    return result


RULE = load()


def prior(name):
    grade = TABLE[name]['grade']
    return dict(original=grade,**RULE.get(name,dict.fromkeys(LEVELS,grade)))


GUIDE = """コンボとシナジーの評価補正はカード本文と構成から判断する。
条件タグは確認候補。タグ外の相互作用や競合も検討する。必要な色・順序・対象・妨害された場合を確認する。
成立率や誘発回数を仮定せず、固定加点や二重評価を避ける。根拠が弱ければ保留する。
補正は {"card":"正式名","direction":"up","reason":"具体的な根拠と制約"} の配列。
direction は up（上げる）、down（下げる）、hold（保留）。補正不要なら空配列。"""
PICK = GUIDE + """
各候補は取得済みプールと組み合わせて考え、同じパックの他候補を取得済みと扱わない。
選択したカードに関する補正を回答JSONの adjustments に加え、選択理由にも反映する。"""
JUDGE = GUIDE + """
各デッキの勝ち筋に影響する補正を比較に反映する。回答JSONに adjustments を追加し、
{"A":[...],"B":[...]} の各配列にそのデッキのカードだけを記載する。"""


def validate(items, allowed):
    if not isinstance(items,list):
        raise ValueError('Expected adjustments array')
    seen = set()
    for row in items:
        if (not isinstance(row,dict) or set(row)!={'card','direction','reason'}
                or not isinstance(row['card'],str) or row['card'] not in allowed
                or row['card'] in seen or row['direction'] not in ('up','down','hold')
                or not isinstance(row['reason'],str) or not row['reason'].strip()):
            raise ValueError('Invalid adjustment: check card, direction and reason')
        seen.add(row['card'])
    return items


def evidence(pool,pack=(),*,deck=False):
    """Unscored context. No thresholds, combo probabilities or simulated effects."""
    if (deck and sum(pool.values())!=40) or any(
            n not in TABLE or type(q)!=int or q<=0 for n,q in pool.items()):
        raise ValueError('Check TRK names and quantities. A deck requires 40 cards.')
    def hints(names):
        return {n:LABELS[RULE[n]['condition']] for n in sorted(set(names)) if n in RULE}
    return dict(version=VERSION,owned=hints(pool),offered=hints(pack))


if __name__=='__main__':
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name',nargs='?')
    parser.add_argument('--deck',type=Path)
    args = parser.parse_args()
    if args.name and args.name not in TABLE:
        parser.error('Unknown card')
    if args.deck:
        from judge import parse_deck
        deck = parse_deck(args.deck.read_text(encoding='utf8'))
        if args.name and args.name not in deck:
            parser.error('Card missing from deck')
        from trk_cards import CACHE
        details = json.loads(CACHE.read_text(encoding='utf8'))
        result = dict(system=GUIDE+' 回答JSONのadjustmentsに補正の配列を入れる。',
                      deck=deck,cards={n:details[n] for n in deck},
                      conditional=evidence(deck,deck=True))
        if args.name:
            result['focus'] = args.name
    else:
        result = {n:prior(n) for n in ([args.name] if args.name else TABLE)}
    print(json.dumps(result,ensure_ascii=False,indent=2))
