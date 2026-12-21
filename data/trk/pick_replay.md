# TRK 実ピック比較

17Lands TRK PremierDraftCombined（CC BY 4.0）の ContenderDraft を再集計。各手で本人の取得履歴と提示パックを使用。異なる候補が2種類以上ある手のみ。同名の重みは合算し、最頻候補の同率時はID順。最大化は各ドラフトで seed 42＋収録順（0始まり）、8サンプル。

## 本人との一致率とBot間の相違率

| 範囲 | 手数 | ALSA抽選期待 | ＋色抽選期待 | ALSA最頻 | ＋色最頻 | 従来最大化 | 縮小最大化 | ＋色最頻と縮小の相違率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 全体 | 46878 | 29.34% | 39.31% | 39.18% | 51.50% | 37.32% | 37.44% | 55.08% |
| Pack 1 | 15626 | 30.11% | 36.94% | 41.70% | 50.90% | 32.50% | 33.55% | 59.02% |
| P1P1 | 1202 | 29.21% | 29.21% | 57.07% | 57.07% | 28.70% | 29.70% | 65.06% |
| 縮小に点差あり | 40345 | 26.46% | 36.62% | 36.86% | 49.03% | 35.11% | 34.84% | 58.45% |
| 本人が常にメイン採用 | 29596 | 25.22% | 35.94% | 36.62% | 49.68% | 34.21% | 34.22% | 58.22% |
| 縮小の全候補が同点 | 6533 | 47.13% | 55.90% | 53.50% | 66.75% | 50.97% | 53.50% | 34.24% |
| Pack 2 | 15626 | 29.39% | 40.59% | 38.64% | 51.88% | 36.93% | 37.18% | 57.83% |
| Pack 3 | 15626 | 28.53% | 40.39% | 37.19% | 51.72% | 42.53% | 41.60% | 48.39% |
| P1P1 縮小のみ黒・赤・黒赤 | 421 | 27.24% | 27.24% | 52.97% | 52.97% | 23.04% | 11.40% | 100.00% |
| 7勝 | 6669 | 30.24% | 40.07% | 40.22% | 52.30% | 37.59% | 37.83% | 54.55% |
| P1P1 ＋色のみ黒・赤・黒赤 | 62 | 27.96% | 27.96% | 62.90% | 62.90% | 12.90% | 4.84% | 100.00% |

## ＋色最頻と縮小が分かれた手での本人の選択

| 範囲 | 手数 | ＋色最頻 | 縮小 | その他 |
|---|---:|---:|---:|---:|
| 全体 | 25820 | 11128 | 4538 | 10154 |
| Pack 1 | 9222 | 4112 | 1400 | 3710 |
| P1P1 | 782 | 418 | 89 | 275 |
| 縮小に点差あり | 23583 | 9845 | 4121 | 9617 |
| 本人が常にメイン採用 | 17230 | 7353 | 2779 | 7098 |
| 縮小の全候補が同点 | 2237 | 1283 | 417 | 537 |
| Pack 2 | 9037 | 3898 | 1602 | 3537 |
| Pack 3 | 7561 | 3118 | 1536 | 2907 |
| P1P1 縮小のみ黒・赤・黒赤 | 421 | 223 | 48 | 150 |
| 7勝 | 3638 | 1608 | 643 | 1387 |
| P1P1 ＋色のみ黒・赤・黒赤 | 62 | 39 | 3 | 20 |

## P1P1 の色別選択数（土地はその他）

| 選択者 | 白 | 青 | 黒 | 赤 | 緑 | 黒赤2色 | その他 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 人間 | 123 | 127 | 184 | 279 | 256 | 47 | 186 |
| ALSA＋色 | 184 | 89 | 260 | 233 | 255 | 32 | 149 |
| 従来 | 266 | 16 | 125 | 456 | 120 | 42 | 177 |
| 縮小 | 14 | 22 | 356 | 451 | 149 | 77 | 133 |

## 収録順で最初の7勝例

本人の選択との一致は模倣の指標。別の選択をした場合の勝敗は不明。

| 手順 | 本人 | ALSA＋色最頻 | 縮小最大化 |
|---|---|---|---|
| P1P1 | Armus, Skin of Evil | Armus, Skin of Evil | L'Rell, Fierce Visionary |
| P1P2 | Hologram Stalker | Hologram Stalker | The Duras Sisters |
| P1P3 | Final Frontier | Plasma Cascade | Plasma Cascade |
| P1P4 | The Inner Light | The Inner Light | Planetary Bombardment |
| P1P5 | Vulcan | Pattern Buffer Preservation | Dominion Supervisor |
| P1P6 | The Traveler | Munitions Enthusiast | Munitions Enthusiast |
| P1P7 | Earth, Sector 001 | Munitions Enthusiast | Munitions Enthusiast |
| P1P8 | Emergency Holographic Crew | Sarcophagus, Ship of the Dead | Sarcophagus, Ship of the Dead |
| P1P9 | Dominion Assault Force | Dominion Assault Force | Dominion Assault Force |
| P1P10 | Command Decision | Relentless Drednok | Reckless Impulse |
| P1P11 | Those Old Scientists | Pet Sehlat | Perils of the Past |
| P1P12 | Orion | Orion | Orion |
| P1P13 | Test of Courage | Test of Courage | Test of Courage |
| P2P1 | Xenobotanist | Xenobotanist | Data, New Life |
| P2P2 | Humpback Whales | Xindi Surveyors | Xindi Surveyors |
| P2P3 | Seven of Nine, Unassimilated | Seven of Nine, Unassimilated | Xenobotanist |
| P2P4 | Warp Speed | Common Goal | Dominion Supervisor |
| P2P5 | Hoshi Sato, Exolinguist | Hoshi Sato, Exolinguist | Hoshi Sato, Exolinguist |
| P2P6 | H.M.S. Bounty, Unlikely Timeship | H.M.S. Bounty, Unlikely Timeship | Dominion Assault Force |
| P2P7 | Ferenginar | Humpback Whales | Humpback Whales |
| P2P8 | D'Vana Tendi, Optimistic Ensign | Humpback Whales | D'Vana Tendi, Optimistic Ensign |
| P2P9 | Guidance Failure | Seven of Nine | Guidance Failure |
| P2P10 | Warp Core | Test of Courage | Erica Ortegas, Plucky Pilot |
| P2P11 | Federation Probe | Federation Probe | Pattern Buffer Preservation |
| P2P12 | Emergency Holographic Crew | Rules of Acquisition | Rules of Acquisition |
| P2P13 | Emergency Holographic Crew | Emergency Holographic Crew | Emergency Holographic Crew |
| P3P1 | Andoria | The Duras Sisters | Dominion Assault Force |
| P3P2 | Plasma Cascade | Zero, Incorporeal Sensate | Dominion Supervisor |
| P3P3 | U.S.S. Voyager, Lone Wanderer | Seven of Nine, Unassimilated | U.S.S. Voyager, Lone Wanderer |
| P3P4 | Energize | Culber and Stamets, Star-Crossed | Cleveland Booker, Empath |
| P3P5 | Warp Speed | Cold-Blooded Crew | Cold-Blooded Crew |
| P3P6 | All Good Things . . . | The Duras Sisters | All Good Things . . . |
| P3P7 | Romulus | Dominion Supervisor | Dominion Supervisor |
| P3P8 | Astute Terraformer | Jake Sisko, War Correspondent | Melkotian Adjudicator |
| P3P9 | Sacred Foundry | Dominion Assault Force | Dominion Assault Force |
| P3P10 | The Measure of a Man | Dominion Supervisor | Dominion Supervisor |
| P3P11 | Vulcan | Dominion Supervisor | Dominion Supervisor |
| P3P12 | Suus Mahna Practitioner | I'm a Doctor, Not a . . . | Suus Mahna Practitioner |
| P3P13 | Cha'DIch Investigator | Cha'DIch Investigator | Cha'DIch Investigator |
