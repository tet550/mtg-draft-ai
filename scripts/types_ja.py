"""タイプ行の日本語訳。Scryfall の日本語版にはタイプ行がないため、日本語版カードの表記に合わせて組み立てる。"""
SUPERTYPES = {"Legendary": "伝説の", "Basic": "基本"}
TYPES = {"Artifact": "アーティファクト", "Creature": "クリーチャー", "Enchantment": "エンチャント",
         "Instant": "インスタント", "Land": "土地", "Sorcery": "ソーサリー"}
SUBTYPES = dict(pair.split("=") for pair in """
Advisor=アドバイザー Aenar=イーナー Android=アンドロイド Ape=類人猿 Artificer=工匠 Assassin=暗殺者 Aura=オーラ
Bajoran=ベイジョー人 Bear=熊 Beast=ビースト Betazoid=ベタゾイド人 Bolian=ボリア人 Borg=ボーグ Brikar=ブリカー人
Cardassian=カーデシア人 Citizen=市民 Cleric=クレリック Communicator=通信機 Construct=構築物
Denobulan=デノビュラ人 Detective=探偵 Dinosaur=恐竜 Doctor=ドクター Druid=ドルイド Dwarf=ドワーフ
El-Aurian=エルオーリア人 Elemental=エレメンタル Elf=エルフ Equipment=装備品 Excalbian=エクスカルビアン
Ferengi=フェレンギ人 Fish=魚 Food=食物 Forest=森 Gate=門 God=神 Gorn=ゴーン人
Hirogen=ヒロージェン Horror=ホラー Human=人間 Illusion=イリュージョン Illyrian=イリリア人 Insect=昆虫 Island=島
Jellyfish=クラゲ Jem'Hadar=ジェムハダー Kelpien=ケルピアン人 Klingon=クリンゴン人 Kwejian=クイジャン人 Leech=ヒル
Medusan=メデューサ人 Melkotian=メルコト人 Merfolk=マーフォーク Mountain=山 Mutant=ミュータント
Na'kuhl=ナクール人 Noble=貴族 Officer=士官 Ooze=ウーズ Orion=オリオン人
Phyrexian=ファイレクシアン Pilot=操縦士 Pirate=海賊 Plains=平地 Planet=惑星 Plant=植物 Praetor=法務官 Q=Q
Rebel=レベル Robot=ロボット Rogue=ならず者 Romulan=ロミュラン人
Saga=英雄譚 Samurai=侍 Scientist=科学者 Scout=スカウト Shapeshifter=多相の戦士 Soldier=兵士 Spacecraft=宇宙船
Spirit=スピリット Spy=スパイ Swamp=沼 Talaxian=タラクシア人 Talosian=タロス人 Tamarian=タマリア人
Tellarite=テラライト人 Tholian=ソリア人 Tiefling=ティーフリング Tribble=トリブル Trill=トリル人
Vampire=吸血鬼 Vau-N'Akat=ヴァウ=ナカット Vorta=ボルタ人 Vulcan=ヴァルカン人
Warlock=邪術師 Warrior=戦士 Whale=鯨 Wizard=ウィザード Wraith=レイス Xindi=ズィンディ人
""".replace("ヴァウ=", "ヴァウ＝").split())


def translate(type_line):
    left, _, right = type_line.partition(" — ")
    words = left.split()
    result = "".join(SUPERTYPES[w] for w in words if w in SUPERTYPES)
    result += "・".join(TYPES[w] for w in words if w not in SUPERTYPES)
    return result + (" — " + "・".join(SUBTYPES[w] for w in right.split()) if right else "")
