# カードの効果の書き方

341枚の効果は [data/effects.txt](../data/effects.txt) に、1枚を1行で書きます。マナ・コスト、種類、パワーとタフネスはカードのデータにあるので、ここに書くのは能力だけです。誤りを直すときも、カードを足すときも、プログラムではなくこのファイルを直します。

## ファイルの形

列はタブ区切りで、番号、カード名、定義、省いたところの順です。`#` で始まる行は読み飛ばします。

```text
207	Planetary Bombardment	cast: if(died: damage 4 @opp.creature else damage 2 @opp.creature)	
```

「省いたところ」は、カードの文章と違うところのメモです。空なら文章どおり、`近:` で始まれば近い効果で代えたもの、`欠:` で始まれば入れていない能力があるものです。

## 例

| カード | 定義 | 読み方 |
|---|---|---|
| 水底のドルイド、タトヨヴァ | `landfall: gain 1, draw 1` | 自分の土地が出るたびに、1点回復して1枚引く |
| 惑星爆撃 | `cast: if(died: damage 4 @opp.creature else damage 2 @opp.creature)` | 相手のクリーチャーに2点。このターンにクリーチャーが死亡していれば4点 |
| 喧嘩腰の艦長 | `combat: pump +1/+0 @my.creature, if(power>=8: keyword menace @that)` | 戦闘の開始時に、自分のクリーチャー1体を +1/+0。自分のパワーの合計が8以上なら、そのクリーチャーに威迫も与える |
| 忠誠の試練 | `cast: choose(exile 1 @any.graveyard.card, draw 1 \| return 1 to=hand @my.graveyard.creature)` | どちらか1つを選ぶ |
| エンタープライズNX-01 | `enters: stun 1 @opp.creature; station 6: has flying vigilance` | 出たときに相手のクリーチャーをタップして麻痺させる。蓄積カウンターが6個で、飛行と警戒を持つクリーチャーになる |
| 抜け目ないテラフォーマー | `act{6, less=names, once}: pump +2/+2 @self` | 6マナで +2/+2。名前の違う土地の数だけ軽く、1ターンに1回だけ |
| ヴァルカン星人の秘密 | `chapter: fight 1 @opp.creature \| gain 3 \| return 1 to=hand @my.graveyard.creature` | 英雄譚の第1章から第3章 |

## 文法

能力を `; ` でつなぎます。能力の形は4つです。

| 形 | 例 | 意味 |
|---|---|---|
| `いつ: 効果, 効果` | `dies: damage 1 @any` | きっかけが起きたら、効果を前から順に行う |
| `いつ{条件}: 効果` | `you.attack{power>=8}: …` | 条件を満たすときだけ行う。条件を `, ` で並べたら、すべて満たすとき |
| `act{費用}: 効果` | `act{2, tap}: draw 1, discard 1` | 費用を払って使う。`discard{…}` と `graveyard{…}` も同じ |
| `語 …` | `buff +1/+1 @my.other.creature` | 場にあるあいだ、ずっと働く |

効果は `動詞 語 指定=値 @対象` の順に書きます。

- きっかけを `/` でつなぐと、どれが起きても働きます（`enters/attacks:`）。
- 数は整数だけです。盤面で決まる数は `x=` に書き、前の数に掛けます。`draw 1 x=names` は、名前の違う土地の数だけ引きます。
- `x=` の数は、その効果を行う直前に1回だけ数えます。前の効果で変わった分も数えるので、順番に気をつけます。
- 相手のものを1つずつ選ぶ効果（`@opp.…` と、相手のクリーチャーを選んだ `@any`）は、対象に取る効果として護法と呪禁を調べます。`each.…`、`@that`、`@it`、`@held`、`@enchanted` と、`sacrifice` は対象に取りません。
- 良い効果は自分のもの、悪い効果は相手のものに書きます。文章が「クリーチャー1体」でも、強化なら `@my.creature`、除去なら `@opp.creature` です。

## いつ

### このカードのきっかけ

| 語 | 起きるとき |
|---|---|
| `cast` | 呪文を唱えて解決したとき。インスタントとソーサリーの効果はここに書く。`cast{sac=…}` は、唱えるときの追加の費用 |
| `enters` | 場に出たとき |
| `dies` | 死亡したとき |
| `attacks`、`hits` | 攻撃したとき、プレイヤーに戦闘ダメージを与えたとき |
| `taps` | タップしたとき。攻撃、配備、費用のどれでも起きる |
| `charged` | 蓄積カウンターが置かれたとき |
| `chapter` | 英雄譚の章。第1章から順に `\|` で区切る |
| `equipped.attacks` | この装備品が付いたクリーチャーが攻撃したとき |
| `graveyard.dilemma` | このカードが墓地にあり、自分がモードを選んだとき |

### ターンのきっかけ

| 語 | 起きるとき |
|---|---|
| `upkeep`、`opp.upkeep`、`each.upkeep` | 自分、相手、両方のアップキープ |
| `main` | 自分の第1メインの開始 |
| `combat` | 自分の戦闘の開始 |
| `end`、`each.end` | 自分、両方の終了時 |

### 起きたことへのきっかけ

とくに書かなければ、自分が行ったことや、自分のものに起きたことです。

| 語 | 起きるとき |
|---|---|
| `landfall` | 自分の土地が場に出たとき（上陸） |
| `draws`、`gains` | 1枚引くたび、ライフを得るたび |
| `dilemma` | 呪文か能力のモードを選んだとき（ジレンマに直面）。1つの呪文や能力につき1回 |
| `you.attack` | 攻撃したとき。クリーチャーの数によらず1回 |
| `leaves.graveyard` | 自分の墓地からカードが離れたとき。まとめて離れたら1回 |
| `creature.enters`、`artifact.enters` | ほかの自分のクリーチャー、トークンでないほかの自分のアーティファクトが場に出たとき |
| `creature.dies` | ほかのクリーチャーが死亡したとき。相手のものも含む |
| `my.creature.dies` | 自分のクリーチャーが死亡したとき。このカードも含む |
| `artifact.hits`、`countered.hits` | 自分のアーティファクト・クリーチャー、カウンターが置かれた自分のクリーチャーが、プレイヤーに戦闘ダメージを与えたとき |
| `my.creature.targeted` | 自分のクリーチャーが、相手の呪文か能力の対象になったとき |
| `casts.種類` | その種類の呪文を唱えたとき。`creature/spacecraft`、`noncreature`、`enchantment`、`saga`（英雄譚）、`spacecraft`（宇宙船）、`historic`（歴史的）、`modal`（モードを選ぶ呪文）、`second`（そのターンの2つ目） |
| `plays.exiled` | 追放されているカードを使ったとき |
| `opp.draws` | 相手が1枚引くたび |
| `opp.casts`、`opp.casts.noncreature` | 相手が呪文を、クリーチャーでない呪文を唱えたとき |

### 払って使う能力

| 語 | 使い方 |
|---|---|
| `act{費用}` | 場で使う。`sorcery` を付けると、自分のメインだけで使える |
| `discard{費用}` | 手札から捨てて使う |
| `graveyard{費用}` | 墓地で使う。使うと追放する。`bottom` を付けると、追放の代わりに山札の下に置く |

費用は `, ` で並べます。

| 費用 | 意味 |
|---|---|
| `2`、`3GG`、`UU` | マナ。色もカードどおりに書く |
| `tap` | このカードをタップする |
| `tap=3.creature.artifact` | 自分のアーティファクト・クリーチャーを3体タップする |
| `sac=self`、`sac=my.creature` | 生け贄に捧げる |
| `discard=1`、`life=1` | 手札を捨てる、ライフを払う |
| `remove=3` | このカードのカウンターを取り除く |
| `exile=my.graveyard.card` | 追放する |
| `less=names` | 名前の違う土地の数だけ、マナを軽くする |

`once`（1ターンに1回）と `names>=7`（名前の違う土地が7つ以上）は、使える条件です。

## 効果

`N` は数、`…` は対象です。どれを選ぶかは [AI の文書](ai.md#対象の選び方)にあります。

### 手札・山札・墓地

| 語 | すること |
|---|---|
| `draw N`、`discard N` | 引く、手札を捨てる。`@opp` なら相手、`@both` なら両者 |
| `mill N`、`surveil N` | 自分の山札の上から墓地に置く、諜報を行う |
| `search N 種類 to=…` | 自分の山札から探し、切り直す。`@opp` なら相手が自分の山札から探す。`search all same_name` は、このカードと同じ名前のものをすべて探す |
| `dig N 種類 to=… rest=…` | 山札の上から N 枚を見て、種類に合う1枚を `to` へ、残りを `rest` へ置く。`take=2` は2枚、`take=all` は合うものすべて。`from=opp.library` は相手の山札 |
| `dig until 種類 …` | 種類に合うものが `take` の枚数だけ出るまで、上からめくる |
| `impulse N` | 山札の上から N 枚を追放し、期限まで使えるようにする。`impulse 1 nonland` は、土地でないカードが出るまで追放し、それを使う。`any_mana` は、どの色のマナでも唱えられる。`from=opp.library` は相手の山札から。`@opp` は、自分の山札から追放して相手が使う |
| `freecast 種類 from=…` | 種類に合うものが出るまで山札の上から追放し、それをただで唱える。唱えないことも選べる。`from=my.library`（発見）では、唱えなければ手札に加え、残りを下に置く。`from=opp.library` では、唱えないものも残りも追放したままにする |
| `return N to=… @…` | 墓地か手札のカード（`@held` なら追放してあるカード）を、手札、場、山札の上か下に移す。場には、カードの持ち主が出す。`finality` は最終カウンターを、`counter=1` は +1/+1 カウンターを置いて出す |
| `take @opp.hand.nonland` | 相手の手札を見て、1枚追放する。`playable=2` は、持ち主が2マナ多く払えば使える |
| `exile N @…graveyard.…`、`exile N @my.hand.card` | 墓地か手札から追放する |

### ライフとダメージ

| 語 | すること |
|---|---|
| `gain N`、`lose N` | ライフを得る、失う。`lose 2 @opp` は相手、`@both` は両者 |
| `damage N @…` | ダメージを与える。`@any` はクリーチャーかプレイヤー |
| `fight N @opp.creature` | 自分のクリーチャー N 体までが、相手のクリーチャー1体と格闘する。`oneway` なら、相手からはダメージを受けない |
| `prevent` | このターン、自分のライフは減らない |

### 取り除く・動かす

| 語 | すること |
|---|---|
| `destroy …`、`exile …` | 破壊する、追放する。`exile held …` は、このカードに結び付けて追放し、あとで `@held` で使う。`exile until=leaves …` は、このカードが場を離れたら戻る |
| `bounce …` | 持ち主の手札に戻す。`at=end` なら次の終了時 |
| `tuck …` | 持ち主が、山札の上か下に置く |
| `sacrifice …` | 持ち主が選んで生け贄に捧げる |
| `tap …`、`untap …` | タップする、アンタップする |
| `stun N …` | タップし、麻痺カウンターを N 個置く |
| `control …`、`give …` | 自分が、相手がコントロールを得る。`control haste until=end` は、ターンの終わりまで奪い、アンタップして速攻を与える |
| `flicker …` | 追放し、次の終了時に戻す |
| `assimilate …` | 同化する。+1/+1 カウンターを1個置き、ボーグ・アーティファクト・クリーチャーとして自分の場に出す |

### 強くする・弱くする

| 語 | すること |
|---|---|
| `pump +P/+T …` | ターンの終わりまで修整する。`until=next` なら、次の自分のターンの始めまで |
| `keyword 性質 … @…` | ターンの終わりまで[性質](#性質)を与える |
| `counter N …` | +1/+1 カウンターを置く。クリーチャーでなければ何もしない。`counter double` は、いまある数と同じだけ置く |
| `charge N …` | 蓄積カウンターを置く |
| `mark N` | このカードに、数えるためのカウンターを置く（探索カウンターなど）。`mark clear` はすべて取り除く |
| `stage N` | このカードの段階を N にする。起動型能力で段階が進むカードに使う。カウンターではない |
| `become P/T @self` | もとのパワーとタフネスを変える |
| `become copy counters @any.…` | このカードを、選んだもののコピーにする。カウンターも同じだけ置く |
| `explore @it` | 探検を行う |
| `extra_counter` | このターン、自分のパーマネントに置くカウンターを、種類ごとに1個増やす |

### 出す・そのほか

| 語 | すること |
|---|---|
| `token 1/1 officer` | トークンを出す。`x=2` なら2体。`@opp` なら相手が出す |
| `token treasure` | 名前の付いたトークンを出す。`treasure`（宝物）、`clue`（手掛かり）、`food`（食物）、`planet`（タップ状態の新惑星。好きな色のマナを出す土地） |
| `copy … @…` | 選んだもののコピーをトークンで出す。`haste` などの性質を足せる。`tapped` はタップ状態。`@my.graveyard.…` なら、そのカードを追放してコピーを出す |
| `add 色` | マナを加える。`add RG` は赤か緑、`x=2` なら2個 |
| `negate @opp.spell` | 呪文を打ち消す。`unless=3` なら、相手が3マナ払えば打ち消さない |
| `target @…` | 選ぶだけ。続く `this_turn` が `that` で受ける |
| `no_hand_limit`、`extra_turn` | このターンの終わりに手札を捨てない、追加のターンを1回得る（1試合に1回まで） |

### 組み合わせ

| 語 | 意味 |
|---|---|
| `if(条件: 効果 else 効果)` | 条件で分ける。`else` は省ける |
| `choose(効果 \| 効果)` | モードを1つ選ぶ。`choose2` は違う2つを選ぶ。ジレンマは、どちらも1回 |
| `oppchoose(効果 \| 効果)` | 相手が選ぶ |
| `may(費用: 効果 else 効果)` | 費用を払うかどうかを選ぶ。`may(0: …)` は、ただでするかどうかを選ぶ。キッカーもこの形で書く |
| `this_turn(きっかけ: 効果)` | このターンのあいだだけ働くきっかけ。`that.dies`、`that.hits`、`creature.enters` の3つ |
| `効果 else(効果)` | 前の効果で何も見つからなかったときに行う |
| `-` | 何もしない。使えないモードや、省いた章に書く |

### 指定

| 指定 | 値 |
|---|---|
| `to=` | `hand`、`battlefield`、`battlefield.tapped`、`library.top`、`library.bottom`、`playable`（追放したまま、いつまでも使える） |
| `rest=` | `bottom`、`graveyard`、`exile` |
| `until=` | `end`、`next`、`leaves`、`ever`。出したもの（`token`、`copy`、`dig`）に付けた `end` は、次の終了時に生け贄に捧げる。`impulse` の `next` は、次の自分のターンの終わりまで |
| `at=end` | 次の終了時に行う |
| `charge=7` | 蓄積カウンターを置いて場に出す（`search` だけ） |

## 対象と範囲

`@` のあとに、誰の、どこの、どんなものかを書きます。

| 書き方 | 意味 |
|---|---|
| `@self`、`@that`、`@it` | このカード、直前に選んだもの、きっかけを起こしたもの |
| `@held`、`@enchanted` | このカードで追放したもの、このオーラが付いたもの |
| `@opp`、`@both` | 相手、両方のプレイヤー |
| `@my.creature`、`@opp.creature`、`@any.creature` | 自分の、相手の、どちらかの1体 |
| `@my.other.creature` | このカードを除く、自分の1体 |
| `@each.my.creature`、`@each.opp.creature`、`@each.creature` | 自分の、相手の、両方のすべて。`each.my.other` と `each.other` は、このカードを除く |
| `@2.my.creature`、`@x.opp.creature` | 違う2体まで、X 体まで |
| `@my.graveyard.…`、`@any.graveyard.…`、`@my.hand.…`、`@opp.hand.…` | 墓地や手札のカード |
| `@milled.…` | 直前の `mill` で墓地に置いたカード |
| `@opp.spell`、`@opp.spell.noncreature` | 相手が唱えた呪文 |

種類と条件は `.` でつなぐと「かつ」、`/` でつなぐと「または」です。`.` が先に結び付き、範囲は全体にかかります。`@opp.artifact.mv<=3/enchantment.mv<=3` は、相手の、マナ総量3以下のアーティファクトかエンチャントです。

| 種類と条件 | 中身 |
|---|---|
| カードの種類 | `creature`、`noncreature`、`artifact`、`nonartifact`、`enchantment`、`spacecraft`、`equipment`、`aura`、`instant`、`sorcery`、`land`、`nonland`、`permanent`、`card`（何でも）、`legendary` |
| 土地の種類 | `basic`、`planet`（惑星）、`plains`、`mountain` |
| クリーチャー・タイプ | `klingon`、`officer`、`whale`、`nondoctor` |
| トークン | `token`、`nontoken`、`treasure` |
| 色 | `green`、`white` |
| 状態 | `tapped`、`attacking`、`fighting`（攻撃かブロックをしている）、`countered`（種類を問わず、カウンターがある） |
| 数 | `mv<=3`（マナ総量。`mv<=lands` は自分の土地の数以下）、`power>=4`、`power<=2` |
| 名前 | `same_name`（このカードと同じ名前） |

## 数と条件

| 数（`x=` に書く） | 中身 |
|---|---|
| `names` | 自分の土地の、違う名前の数。新惑星はまとめて1つ |
| `types`、`types/5` | 自分の、ボーグでないクリーチャーが持つクリーチャー・タイプの種類の数。その5分の1（切り捨て） |
| `count(範囲)` | 範囲に合うものの数。`count(my.creature.artifact)` など |
| `self.power`、`that.power`、`best.power` | このカード、直前に選んだもの、自分のクリーチャーで最大のパワー |
| `self.counters` | このカードのカウンターの数 |
| `gained+1`、`opp.lost`、`dilemmas` | このターンに得たライフに1を足した数、相手がこのターンに失ったライフ、このターンのジレンマの回数 |
| `my.life`、`x` | 自分のライフ、唱えるときに決めた X |

| 条件 | 満たすとき |
|---|---|
| `names>=N`、`types>=N`、`lands>=N`、`count(範囲)>=N` | 数が N 以上 |
| `power>=8`、`self.power>=4` | 自分のクリーチャーのパワーの合計、このカードのパワー |
| `mark>=N`、`stage>=N`、`stage==N` | このカードの、数えるためのカウンターの数、段階（始めは0） |
| `life<=0` | 自分のライフ |
| `mv==2` | きっかけになった呪文のマナ総量 |
| `once`、`second_time` | このターンで、このカードの最初の1回、2回目 |
| `my.turn` | 自分のターン |
| `died`、`returned`、`faced` | このターンに、クリーチャーが死亡した、場のもの（トークンも）が自分の手札に戻った、自分がモードを選んだ |
| `cast.noncreature`、`entered.equipment/spacecraft` | このターンに、自分がクリーチャーでない呪文を唱えた、自分の装備品か宇宙船が出た |
| `self.attacked` | このカードがこのターンに攻撃した |
| `cast`、`untapped` | 唱えて場に出た、アンタップ状態で場に出た |
| `creature`、`artifact` | このカードがクリーチャーである、マナの使い道がアーティファクトである（`mana{artifact}` だけ） |
| `held` | このカードで追放したカードが残っている |
| `target.attacking`、`under_attack` | 対象が攻撃している、自分が攻撃されている |
| `not 条件` | 条件を満たさないとき |

## 常に働く能力

`@my.…` は、合うもののすべてに働きます（オーラは、付けた1つだけ）。語のすぐ後に `{条件}` を付けると、満たすあいだだけ働きます（`cheaper{under_attack} 2`）。

| 語 | 意味 |
|---|---|
| `has 性質 …` | このカードが性質を持つ。`has flying{my.turn}` のように条件を付けられる |
| `mana 色` | タップして、書いた色のうち1色のマナを1個出す。`C` は無色。土地は色をすべてここに書く |
| `enters.tapped` | タップ状態で出る。`{not lands>=2}` はほかの土地が2つ以上ないとき、`{unless life=2}` は2点払わないとき |
| `buff +P/+T @…` | 修整する。`x=` も使える |
| `grant 性質 @…` | 性質を与える。`grant mana G @…` は、そのクリーチャーがタップで緑マナを出せるようになる。`x=2` なら2個 |
| `station N: 能力` | 宇宙船。蓄積カウンターが N 個以上のときだけ、その能力を持つ。いちばん大きい N で、アーティファクト・クリーチャーになる |
| `equip{費用}: +P/+T` | 装備品 |
| `aura +P/+T 性質 @…` | オーラ。書いた対象に付き、付いているあいだ修整する。性質だけでもよい |
| `beam 3G` | ビーム転送。自分のクリーチャーを1体手札に戻し、このマナを払えば、墓地から唱えられる。そのあと追放する |
| `landcycling 2` | 基本土地サイクリング |
| `ward 2` | 護法 |
| `cheaper N` | 唱える費用の、色のない部分が N 軽くなる |
| `play 種類 from=…` | `graveyard` か `library.top` から使える。`once` は1ターンに1回、`finality` は最終カウンターを置いて出す。`play self` は、このカード自身 |
| `extra_land`、`lands_untapped` | 土地をもう1つ置ける、自分の土地がアンタップ状態で出る |
| `enters.with counter N @…`、`enters.with charge N @…` | カウンターを足して場に出る |
| `double draw`、`double counter @…`、`double charge @…` | 引く枚数、置くカウンター（種類を問わない）、置く蓄積カウンターを2倍にする |
| `twice attacks`、`twice gains`、`twice dies` | 攻撃、ライフを得ること、死亡で起きる自分のきっかけが、もう1回起きる |
| `unblockable_by 種類` | その種類のクリーチャーにはブロックされない |
| `survive @…` | +1/+1 カウンターのあるクリーチャーが破壊されるとき、代わりに +1/+1 カウンターとダメージをすべて取り除く |
| `cant_lose{life<=0}` | ライフが0以下でも負けない。山札切れでは負ける |
| `cant_sac treasure` | 宝物を生け贄に捧げられない（マナにもできない） |
| `tokens_become 3/3 illusion artifact` | 自分が出すトークンは、すべてこのトークンになる |
| `beam_all` | 自分の墓地のインスタントとソーサリーは、マナ・コストと同じ費用のビーム転送を持つ。そのために、このカードを手札に戻すことはできない |

### 性質

`flying`、`reach`、`menace`、`trample`、`first_strike`、`double_strike`、`deathtouch`、`lifelink`、`vigilance`、`haste`、`flash`、`defender`、`hexproof`（呪禁）、`indestructible`（破壊不能）、`uncounterable`（打ち消されない）、`unblockable`（ブロックされない）、`cant_block`（ブロックできない）、`cant_attack_alone`（1体では攻撃できない）、`not_creature`（クリーチャーではない）、`frozen`（アンタップせず、ビーム転送のために戻せない）。

### トークンに付ける語

クリーチャー・タイプ（`officer`、`klingon`、`warrior`、`borg`、`illusion`、`romulan`、`worm`、`bird`、`dog`、`ooze`、`slug`）、`artifact`、`legendary`、`tapped`、性質。色は、使うカードがないので書きません。

## 対応状況

土地でない300枚と、土地41枚の状況です。使用枚数は、17Lands の実際のドラフトのデッキに入っていた枚数の割合です。**定義として書けた数で、対戦させて確かめたものではありません。**

| | 土地でないカード | 使用枚数 | 土地 |
|---|---:|---:|---:|
| 文章どおり | 256枚 | 95.5% | 38枚 |
| 近い効果で代えた（`近:`） | 23枚 | 3.8% | 0枚 |
| 入れていない能力がある（`欠:`） | 21枚 | 0.8% | 3枚 |

- 実際のドラフトのデッキの84.1%は、`欠:` のカードを1枚も含みません。
- `欠:` の21枚のうち10枚は、能力を何も書いていません（使用枚数の0.3%）。パワーとタフネスだけのクリーチャーなどとして働きます。

| | カード（使用枚数の多い順） |
|---|---|
| 近い効果で代えた | First Contact、Khaaaaaaaaaaaannn!、Tal Shiar Analyst、Species 8472、Culber and Stamets、Subcommander T'Pol、Nyota Uhura、Pure Energy、All Good Things . . .、The Inner Light、The Holodeck、Q, Stacking the Deck、Lieutenant Commander Data、Those Old Scientists、Khan, Vengeful Heart、Dominion Infiltration、Kobayashi Maru Scenario、The Needs of the Many、Decree of Pain、Torbran、Mogis、Brazen Bluff、Bruvac |
| 入れていない能力がある | Wesley Crusher、Gwyndala、Kira Nerys、Genesis Device、Captain Benjamin Sisko、The City on the Edge of Forever、Ertai Resurrected、Dathon, His Heart Open、Drivnod、Stella Lee、Flare of Fortitude |
| 能力を何も書いていない | Kai Winn、Lwaxana Troi、Engineered Explosives、Peace in Our Time、Combadge、Sen Triplets、Infinite Diversity、Thada Adel、Sisay, Weatherlight Captain、Arcum Dagsson |
| 入れていない能力がある土地 | Shizo, Death's Storehouse、Starfleet Academy、Talon Gates of Madara |

何を省いたかは、`data/effects.txt` の4列目にあります。

書かないと決めているものは3つです。

- 見るだけの効果（手札を見る、山札の上を見るなど）。AI は使えないためです。
- クリーチャー・タイプを変える効果。影響するカードがほとんどないためです。
- AI へのヒント。使い方はすべて、実行して決めます。

## 足すとき・直すとき

1. カードの文章をデータで読み（記憶で書かない）、今ある語で書く。書けない部分は省き、4列目に書く。
2. 新しい語が要るなら、この文書の表に足してから、プログラムに足す。1枚のためだけの語は、使用枚数が0.1%に届かなければ足さずに `欠:` にする。
3. `check` で、読めることと、効果が実際に起きることを確かめる（[確かめ方](spec.md#確かめ方)）。
