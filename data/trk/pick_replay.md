# TRK 実ピック比較

17Lands TRK PremierDraftCombined（CC BY 4.0）の ContenderDraft を再集計。各手で本人の取得履歴と提示パックを使用。異なる候補が2種類以上ある手のみ。同名の重みは合算し、最頻候補の同率時はID順。最大化は各ドラフトで seed 42＋収録順（0始まり）、8サンプル。

## 本人との一致率とBot間の相違率

| 範囲 | 手数 | ALSA抽選期待 | ＋色抽選期待 | ALSA最頻 | ＋色最頻 | 従来最大化 | 縮小最大化 | ＋色最頻と縮小の相違率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 全体 | 46878 | 29.34% | 39.79% | 39.18% | 51.58% | 37.37% | 37.53% | 52.59% |
| Pack 1 | 15626 | 30.11% | 35.33% | 41.70% | 49.99% | 32.58% | 33.36% | 57.27% |
| P1P1 | 1202 | 29.21% | 29.21% | 57.07% | 57.07% | 29.70% | 30.20% | 64.39% |
| 縮小に点差あり | 40422 | 26.43% | 37.24% | 36.79% | 49.25% | 35.10% | 34.88% | 55.45% |
| 本人が常にメイン採用 | 29596 | 25.22% | 36.74% | 36.62% | 50.02% | 34.21% | 34.28% | 55.24% |
| 縮小の全候補が同点 | 6456 | 47.58% | 55.75% | 54.09% | 66.17% | 51.56% | 54.09% | 34.68% |
| Pack 2 | 15626 | 29.39% | 42.03% | 38.64% | 52.46% | 37.43% | 37.51% | 55.69% |
| Pack 3 | 15626 | 28.53% | 42.01% | 37.19% | 52.30% | 42.09% | 41.72% | 44.80% |
| P1P1 縮小のみ黒・赤・黒赤 | 422 | 27.66% | 27.66% | 54.03% | 54.03% | 23.70% | 11.61% | 100.00% |
| 7勝 | 6669 | 30.24% | 40.43% | 40.22% | 51.96% | 38.10% | 38.36% | 51.69% |
| P1P1 ＋色のみ黒・赤・黒赤 | 54 | 27.53% | 27.53% | 62.96% | 62.96% | 16.67% | 5.56% | 100.00% |

## ＋色最頻と縮小が分かれた手での本人の選択

| 範囲 | 手数 | ＋色最頻 | 縮小 | その他 |
|---|---:|---:|---:|---:|
| 全体 | 24651 | 10788 | 4200 | 9663 |
| Pack 1 | 8949 | 3956 | 1358 | 3635 |
| P1P1 | 774 | 416 | 93 | 265 |
| 縮小に点差あり | 22412 | 9544 | 3736 | 9132 |
| 本人が常にメイン採用 | 16349 | 7148 | 2488 | 6713 |
| 縮小の全候補が同点 | 2239 | 1244 | 464 | 531 |
| Pack 2 | 8702 | 3829 | 1493 | 3380 |
| Pack 3 | 7000 | 3003 | 1349 | 2648 |
| P1P1 縮小のみ黒・赤・黒赤 | 422 | 228 | 49 | 145 |
| 7勝 | 3447 | 1505 | 598 | 1344 |
| P1P1 ＋色のみ黒・赤・黒赤 | 54 | 34 | 3 | 17 |

## P1P1 の色別選択数（土地はその他）

| 選択者 | 白 | 青 | 黒 | 赤 | 緑 | 黒赤2色 | その他 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 人間 | 123 | 127 | 184 | 279 | 256 | 47 | 186 |
| ALSA＋色 | 184 | 89 | 260 | 233 | 255 | 32 | 149 |
| 従来 | 237 | 14 | 149 | 458 | 117 | 40 | 187 |
| 縮小 | 10 | 21 | 362 | 453 | 139 | 78 | 139 |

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
| P1P8 | Emergency Holographic Crew | Sarcophagus, Ship of the Dead | Stray from History |
| P1P9 | Dominion Assault Force | Dominion Assault Force | Dominion Assault Force |
| P1P10 | Command Decision | Relentless Drednok | Battle-Scarred Survivalist |
| P1P11 | Those Old Scientists | Pet Sehlat | Perils of the Past |
| P1P12 | Orion | Orion | Guidance Failure |
| P1P13 | Test of Courage | Test of Courage | Test of Courage |
| P2P1 | Xenobotanist | Xenobotanist | Data, New Life |
| P2P2 | Humpback Whales | Xindi Surveyors | Xindi Surveyors |
| P2P3 | Seven of Nine, Unassimilated | Seven of Nine, Unassimilated | Xenobotanist |
| P2P4 | Warp Speed | Common Goal | Dominion Supervisor |
| P2P5 | Hoshi Sato, Exolinguist | Hoshi Sato, Exolinguist | Hoshi Sato, Exolinguist |
| P2P6 | H.M.S. Bounty, Unlikely Timeship | H.M.S. Bounty, Unlikely Timeship | Dominion Assault Force |
| P2P7 | Ferenginar | Humpback Whales | Humpback Whales |
| P2P8 | D'Vana Tendi, Optimistic Ensign | D'Vana Tendi, Optimistic Ensign | D'Vana Tendi, Optimistic Ensign |
| P2P9 | Guidance Failure | Guidance Failure | Guidance Failure |
| P2P10 | Warp Core | Test of Courage | Shuttle Ace |
| P2P11 | Federation Probe | Federation Probe | Pattern Buffer Preservation |
| P2P12 | Emergency Holographic Crew | Rules of Acquisition | Emergency Holographic Crew |
| P2P13 | Emergency Holographic Crew | Emergency Holographic Crew | Emergency Holographic Crew |
| P3P1 | Andoria | Test of Priorities | Dominion Assault Force |
| P3P2 | Plasma Cascade | D-7 Battle Cruiser | Dominion Supervisor |
| P3P3 | U.S.S. Voyager, Lone Wanderer | Seven of Nine, Unassimilated | U.S.S. Voyager, Lone Wanderer |
| P3P4 | Energize | Cleveland Booker, Empath | Cleveland Booker, Empath |
| P3P5 | Warp Speed | Cold-Blooded Crew | Cold-Blooded Crew |
| P3P6 | All Good Things . . . | All Good Things . . . | All Good Things . . . |
| P3P7 | Romulus | Dominion Supervisor | Dominion Supervisor |
| P3P8 | Astute Terraformer | Jake Sisko, War Correspondent | Melkotian Adjudicator |
| P3P9 | Sacred Foundry | Dominion Assault Force | Dominion Assault Force |
| P3P10 | The Measure of a Man | Dominion Supervisor | Dominion Supervisor |
| P3P11 | Vulcan | Dominion Supervisor | Dominion Supervisor |
| P3P12 | Suus Mahna Practitioner | I'm a Doctor, Not a . . . | Suus Mahna Practitioner |
| P3P13 | Cha'DIch Investigator | Cha'DIch Investigator | Cha'DIch Investigator |
