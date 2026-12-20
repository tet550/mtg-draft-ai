"""TRK/SDS pre-release hypotheses. Match the English MTGJSON wording."""
import re

# label, candidate colors, provider, payoff, caveat. Color pairs are not restrictions.
PLANS = {
    'station': ('宇宙船の配備','WU','crew','ship','配備と攻撃・ブロックのタップ競合。召喚酔いとタップ誘発を活用'),
    'borg': ('アーティファクト生物','WB','artifact_body','borg_reward','通常の機体や手掛かりは生物として数えない'),
    'dilemma': ('ジレンマ','UB','modal','choice_reward','モード選択の頻度と誘発元の生存期間を確認'),
    'sacrifice': ('生け贄と死亡誘発','BR','fodder','sacrifice','生け贄の種類とタイミングを確認。終了時に消えるトークンを優先'),
    'landfall': ('上陸','RG','extra_land','landfall','追加の土地供給と通常の土地プレイを区別'),
    'counters': ('カウンター強化','WG','counter_source','counter_reward','強化先の生物と除去への耐性が必要'),
    'spells': ('非生物呪文','UR','noncreature','spell_reward','誘発元を先に置く。攻撃前に使える軽い呪文を確認'),
    'graveyard': ('墓地離脱','BG','leave_grave','grave_reward','先に墓地を作る手段が必要。自分の墓地を参照'),
    'power8': ('合計パワー8','WR','pressure','power_reward','攻撃宣言時の合計を確認。個別のパワーだけでは判定不可'),
    'worlds': ('異なる土地名','UG+','land','world_reward','同名は一度だけ。戦場に並ぶ時期、色源とタップインの損失を確認'),
    'beam': ('転送とETB再利用','全色','etb_body','beam','戻せるのは生物。再展開コストを含める'),
    'federation': ('連邦の種族多様性','WU+','nonborg','federation','戦場の非ボーグの異なる種族数を確認'),
    'tokens': ('トークン生成と強化','全色','token','token_reward','置換で宝物や手掛かり本来の用途を失う場合がある'),
}

# Match partner effects from text. Timing constraints are TRK-specific.
MARU = 'Kobayashi Maru Scenario'
RULES = 'Rules of Acquisition'
COMBOS = {
    'transfer': '3モード選択後、敗北誘発前に譲渡。相手の次のアップキープに敗北を強制できる',
    'reset': '敗北誘発前に明滅。戻った時点で選択履歴をリセット',
    'counter': '敗北モードを選んだ後、その誘発を打ち消す。全モード選択済みになる',
    'sacrifice_nonland': '敗北誘発前に生け贄。Wrangler は攻撃したターンの終了時のみ',
    'destroy_enchantment': '敗北誘発前に自分のエンチャントを破壊。爆薬は蓄積3個、Kirk は自身の生け贄が必要',
}


def tags(c):
    typ = c['type']
    text = re.sub(r'\([^()]*\)', '', c.get('text','')).lower()
    body = 'Creature' in typ
    land = 'Land' in typ
    power = c.get('power','')
    def has(expr):
        return bool(re.search(expr,text))
    # Wording exceptions for mass removal, edicts, fight, bite and lockdown.
    other_removal = has(r'fights up to one target creature|damage equal to their power to target creature|'
                        r'all creatures get -|destroy all (?:nonartifact )?creatures|'
                        r'(?:opponent|player) sacrifices a (?:nontoken )?creature|'
                        r'4/-0|enchanted permanent doesn.t untap|damage to each creature')
    token = has(r'create [^.]*?token|investigate|assimilate ')
    flags = dict(
        land=land, creature=body, noncreature=not body and not land,
        crew=body and power.isdigit() and int(power)>0, ship='Spacecraft' in typ and 'station' in text,
        pressure=body and power.isdigit() and int(power)>=3,
        nonborg=body and 'Borg' not in typ, federation='federation —' in text,
        artifact_body=(body and 'Artifact' in typ) or has(r'create [^.]*artifact creature token'),
        borg_reward=has(r'artifact creatures you control|each artifact creature|number of artifact creatures'),
        modal=has(r'choose (?:one|two|up to one)[^\n]*(?:—|instead\.)\s*•'),
        choice_reward='dilemma' in text,
        token=token,token_reward=has('tokens would be created|tokens you control|copy of target token'),
        fodder=has(r'create [^.]*creature token|when [^.]* dies, create|investigate|assimilate '),
        sacrifice=has(r'sacrifice (?:another |a |an )(?:creature|nonland permanent|artifact)|another creature dies') and 'unless they sacrifice' not in text,
        extra_land=has(r'additional land|create [^.]*planet land token|search your library for [^.]*land[^.]*battlefield|search your library for [^.]*mountain[^.]*battlefield|reveal two land cards'),
        landfall='landfall —' in text, world_reward='differently named lands' in text,
        counter_source=has(r'put [^.]*\+1/\+1 counter|enters? with [^.]*\+1/\+1 counter'),
        counter_reward=has(r'creatures? you control with (?:a |\+1/\+1 )?counters?|counters? would be put|double the number of \+1/\+1'),
        spell_reward=has(r'(?:whenever |have |ve )[^.]*cast[s]? a noncreature spell|noncreature, nonland card in your graveyard'),
        leave_grave=has(r'beam me up|(?:return|exile|cast|put) [^.]*from your graveyard'),
        grave_reward=has(r'leave[s]? your graveyard'), power_reward='total power 8 or greater' in text,
        etb_body=body and has(r'when [^\n]* enter(?:s)?(?: or attacks)?,| enters or attacks,'),
        beam='beam me up' in text,tap_reward='becomes tapped' in text,
        flying=has(r'(?:^|\n|, )flying\b'),reach=has(r'(?:^|\n|, )reach\b'),
        removal=other_removal or has(r'(?:destroy|exile) (?:another |up to one )?target (?:nonartifact |tapped |attacking )?(?:creature(?! card| you control)|nonland permanent)|deals [^\.]* damage to (?:any target|target (?:attacking (?:or blocking )?)?creature)|target creature [^.]*gets -\d+/-[1-9]'),
        transfer='opponent gains control of target nonland permanent you control' in text,
        reset='exile up to one other target nonland permanent you control' in text and 'return' in text,
        counter='counter target' in text and 'triggered ability' in text,
        sacrifice_nonland=has(r'sacrifice (?:an artifact|another|a) nonland permanent'),
        destroy_enchantment=has(r'destroy target (?:artifact or )?enchantment|destroy each nonland permanent'),
        risk='you lose the game' in text, alternate_win='you win the game' in text)
    return sorted(k for k,v in flags.items() if v)
