# TRK セット事前分析

セット事前分析は本文からの仮説。sources は条件を支えるカード、payoffs は報酬側。枚数は重複し得る。色、支払い、順序、対象、競合を本文で再確認し、成立や勝利を断定しない。

TRKとSDSのカードを種類ごとに1回数えます。色は構築候補の例です。各行の枚数は全色合計で、同じカードが複数の役割を持ちます。

| 戦略候補 | 色 | 条件を支える種類 | 報酬側の種類 | 確認事項 |
|---|---|---:|---:|---|
| 宇宙船の配備 | WU | 178 | 17 | 配備と攻撃・ブロックのタップ競合。召喚酔いとタップ誘発を活用 |
| アーティファクト生物 | WB | 39 | 11 | 通常の機体や手掛かりは生物として数えない |
| ジレンマ | UB | 41 | 9 | モード選択の頻度と誘発元の生存期間を確認 |
| 生け贄と死亡誘発 | BR | 41 | 14 | 生け贄の種類とタイミングを確認。終了時に消えるトークンを優先 |
| 上陸 | RG | 18 | 11 | 追加の土地供給と通常の土地プレイを区別 |
| カウンター強化 | WG | 40 | 7 | 強化先の生物と除去への耐性が必要 |
| 非生物呪文 | UR | 111 | 9 | 誘発元を先に置く。攻撃前に使える軽い呪文を確認 |
| 墓地離脱 | BG | 35 | 4 | 先に墓地を作る手段が必要。自分の墓地を参照 |
| 合計パワー8 | WR | 89 | 7 | 攻撃宣言時の合計を確認。個別のパワーだけでは判定不可 |
| 異なる土地名 | UG+ | 41 | 14 | 同名は一度だけ。戦場に並ぶ時期、色源とタップインの損失を確認 |
| 転送とETB再利用 | 全色 | 61 | 11 | 戻せるのは生物。再展開コストを含める |
| 連邦の種族多様性 | WU+ | 175 | 6 | 戦場の非ボーグの異なる種族数を確認 |
| トークン生成と強化 | 全色 | 64 | 2 | 置換で宝物や手掛かり本来の用途を失う場合がある |

## 色ペア別の候補数

色拘束を満たせる非土地の種類数です。無色と混成を含み、タッチは含みません。除去は本文の一部パターンに一致した候補です。

| 色 | 非土地 | 生物 | 2マナ生物 | 除去候補 | モード選択 | 宇宙船 |
|---|---:|---:|---:|---:|---:|---:|
| WU | 123 | 72 | 18 | 8 | 17 | 11 |
| WB | 124 | 74 | 19 | 20 | 15 | 9 |
| WR | 120 | 69 | 18 | 16 | 10 | 9 |
| WG | 122 | 75 | 17 | 9 | 11 | 9 |
| UB | 124 | 73 | 14 | 14 | 22 | 9 |
| UR | 122 | 68 | 16 | 11 | 17 | 10 |
| UG | 122 | 73 | 14 | 4 | 18 | 10 |
| BR | 122 | 71 | 15 | 21 | 14 | 7 |
| BG | 121 | 75 | 15 | 14 | 15 | 7 |
| RG | 119 | 68 | 15 | 12 | 11 | 8 |

## Kobayashi Maru Scenario

| 相方 | 使い方 |
|---|---|
| Rules of Acquisition | 3モード選択後、敗北誘発前に譲渡。相手の次のアップキープに敗北を強制できる |
| Ghost of Illyria | 敗北誘発前に明滅。戻った時点で選択履歴をリセット |
| Ertai Resurrected | 敗北モードを選んだ後、その誘発を打ち消す。全モード選択済みになる |
| Subcommander T'Pol | 敗北モードを選んだ後、その誘発を打ち消す。全モード選択済みになる |
| Dahar Master | 敗北誘発前に生け贄。Wrangler は攻撃したターンの終了時のみ |
| Targ Wrangler | 敗北誘発前に生け贄。Wrangler は攻撃したターンの終了時のみ |
| Engineered Explosives | 敗北誘発前に自分のエンチャントを破壊。爆薬は蓄積3個、Kirk は自身の生け贄が必要 |
| Hull Breach | 敗北誘発前に自分のエンチャントを破壊。爆薬は蓄積3個、Kirk は自身の生け贄が必要 |
| Kirk, Commanding Officer | 敗北誘発前に自分のエンチャントを破壊。爆薬は蓄積3個、Kirk は自身の生け贄が必要 |
| Test of Courage | 敗北誘発前に自分のエンチャントを破壊。爆薬は蓄積3個、Kirk は自身の生け贄が必要 |

## 各戦略の報酬側候補

- **宇宙船の配備**　Borg Cube / Class-F Shuttlecraft / D-7 Battle Cruiser / Deep Space 9 / Enterprise NX-01 / H.M.S. Bounty, Unlikely Timeship / Oberth-Class Starship / Romulan Bird-of-Prey / Sarcophagus, Ship of the Dead / Suurok-Class Science Vessel / U.S.S. Cerritos, Following Up / U.S.S. Discovery, at Black Alert / U.S.S. Enterprise-A, Free Spirit / U.S.S. Enterprise-D, Galaxy-Class / U.S.S. Excelsior, Cutting Edge / U.S.S. Reliant, From Hell's Heart / U.S.S. Voyager, Lone Wanderer
- **アーティファクト生物**　Antagonist Incorporator / Assault Drone / Borg Cube / Collation Trimatrix / Collective Drone / Command Subadjunct / Death Is Irrelevant / Hive Mind Coprocessor / Locutus, the One Who Speaks / Organic Avulsion Unit / Primary Unimatrix Adjunct
- **ジレンマ**　Captain Benjamin Sisko / Elim Garak, Simple Tailor / Gabriel Lorca, Mirror Menace / Jett Reno, Problem Solver / Melkotian Adjudicator / Obsidian Order Operative / Seven of Nine / Tell Me What You See / The Caretaker
- **生け贄と死亡誘発**　Automated Warfare System / Battle-Scarred Survivalist / Dahar Master / Eject the Warp Core / General Chang, Cold Warrior / Gowron, Eager for Battle / Grand Nagus Zek / In the Pale Moonlight / Khan, Vengeful Heart / L'Rell, Fierce Visionary / Phyrexian Tower / Targ Wrangler / The City on the Edge of Forever / The Needs of the Many
- **上陸**　Bristly Bill, Spine Sower / Captain Michael Burnham / Cleveland Booker, Empath / Dal R'El, Augment Orphan / Exploratory Mission / Jake Sisko, War Correspondent / Planetary Patrol / Saurian Explorer / Syndicate Liquidators / Tatyova, Benthic Druid / Xindi Surveyors
- **カウンター強化**　Brad Boimler, Eager Ensign / Bristly Bill, Spine Sower / Dominion Supervisor / Dr. Joseph M'Benga / Phlox, Unorthodox Doctor / Rishkar, Peema Renegade / The Doctor, EMH
- **非生物呪文**　Academy Instructor / Anthropological Mission / Cetacean Ops / Gray and Adira, Forever Joined / Lieutenant Commander Data / Ravenous Cosmozoan / Romulan Bird-of-Prey / Starfleet Spanner Jockey / Tal Shiar Analyst
- **墓地離脱**　Blastoneuron / Hologram Stalker / Sela, Tal Shiar Paradox / Vash, Freelance Archaeologist
- **合計パワー8**　Cantankerous Captain / Hologram Janeway / Kirk, Commanding Officer / La'An Noonien-Singh, Security / Tactical Officer / Una Chin-Riley, Number One / Worf, Honor-Bound Warrior
- **異なる土地名**　Astute Terraformer / Branching Timeline / Captain Pike, Fullness of Time / Cloak and Phaser / Deep Space Scan / Ensign Pavel Chekov / Excalbian Gamemaster / Pah-Wraith / Seven of Nine, Unassimilated / Species 8472 / Suus Mahna Practitioner / The Destruction of Praxis / The Traveler / Warp Speed
- **転送とETB再利用**　Adversary by Algorithm / Boarding Action / Energize / Federation Resupply / Final Frontier / Open Communications / Pattern Buffer Preservation / Pure Energy / Scotty, Miracle Worker / There's Coffee in that Nebula / Transporter Malfunction
- **連邦の種族多様性**　Captain Jonathan Archer / Hoshi Sato, Exolinguist / Infinite Diversity / Saavik, Stoic Student / Sarek, Federation Ambassador / Starfleet Academy
- **トークン生成と強化**　Holo-Engineer / Replicator
