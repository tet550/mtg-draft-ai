"""17Lands の公開データから TRK ドラフトのパック・プール・デッキ・試合を抽出する。Python 3.11+"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
import hashlib
import io
from pathlib import Path
import shutil
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
OUT = ROOT / "data/trk"
SOURCE = "https://data.17landscapes.com/analysis_data"
# 1手1枚取りの8人ドラフトのみ。PremierDraftCombined は ContenderDraft を含む。
FILES = {
    ("draft", "PremierDraftCombined"): "88cce6cc81d87c1ae9920a83fd0dd82999ac54fc527cbfd16e05e6cf6d947fff",
    ("draft", "TradDraft"): "e7760ea2255bf3bb95b1fb3170d83abe96a2111c981eae90a79bc6fa49651e35",
    ("game", "PremierDraftCombined"): "adc19bf9aedd603b5e0d441788b8a3610445ba2616dd4003bc3f70fbdbae2841",
    ("game", "TradDraft"): "f03deb6e08e5a4b400d7a4bc4ce9c6b8e52c48ee0249049689bef494eca3898a",
}
PACK_SIZE = 14
PACKS = 3
SEATS = 8
BASICS = {"Plains", "Island", "Swamp", "Mountain", "Forest"}
HEADERS = {
    "packs": ("draft_id", "event_type", "picks", "packs"),
    "drafts": ("draft_id", "event_type", "wins", "losses", "player_games", "player_win_rate", "picks"),
    "decks": ("draft_id", "build_index", "main_colors", "splash_colors", "cards"),
    "games": ("draft_id", "build_index", "match_number", "game_number", "on_play", "won", "hand", "drawn"),
}


def download(kind, name, sha256):
    path = RAW / f"{kind}_data_public.TRK.{name}.csv.gz"
    if not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        with urlopen(f"{SOURCE}/{kind}_data/{path.name}", timeout=60) as src, part.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        part.replace(path)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha256:
            raise ValueError(f"{path.name}: 配布元が更新されています。内容を確認して SHA256 を更新してください")
    return path


def block(header, prefix):
    """prefix で始まる連続した列の (開始位置, カード名一覧) を返す。"""
    start = next(i for i, key in enumerate(header) if key.startswith(prefix))
    names = [key.removeprefix(prefix) for key in header if key.startswith(prefix)]
    if header[start:start + len(names)] != [prefix + n for n in names] or len(set(names)) != len(names):
        raise ValueError(f"{prefix} 列が不正です")
    return start, names


def join(ids):
    return " ".join(map(str, ids))


def check(picks, seen):
    """手番ごとのピックとパックが、42手そろって互いに矛盾しなければ None、そうでなければ理由。"""
    turns = range(PACKS * PACK_SIZE)
    if any(t not in picks or t not in seen for t in turns):
        return "42手そろっていない"
    if any(len(seen[t]) != PACK_SIZE - t % PACK_SIZE or picks[t] not in seen[t] for t in turns):
        return "パックの枚数が手番と合わないか、ピックがパックにない"
    for t in turns:
        if t % PACK_SIZE < PACK_SIZE - SEATS:
            rest = Counter(seen[t])
            rest[picks[t]] -= 1
            if Counter(seen[t + SEATS]) - rest:
                return "8手後のパックが、初めのパックからピックを除いたものに含まれない"
    return None


def parse_draft(lines):
    header = next(csv.reader([next(lines)]))
    pack_at, names = block(header, "pack_card_")
    ids = {name: i for i, name in enumerate(names)}
    fields = [header.index(k) for k in ("draft_id", "event_type", "event_match_wins", "event_match_losses",
                                        "pack_number", "pick_number", "pick")]
    tail = len(header) - pack_at
    player_at = [header.index(k) - pack_at for k in ("user_n_games_bucket", "user_game_win_rate_bucket")]
    if max(fields) >= pack_at or min(player_at) < len(names):
        raise ValueError("列の並びが想定と異なります")
    drafts, seen, players = {}, {}, {}
    for line in lines:
        # カード名を含む先頭の列だけ CSV として読む。パックの列から後ろはすべて数なので、右からカンマで分ける。
        head, *rest = line.rstrip("\r\n").rsplit(",", tail)
        row = next(csv.reader([head]))
        if len(row) != pack_at or len(rest) != tail:
            raise ValueError(f"列数が不正です: {line[:100]}")
        draft, event, wins, losses, pack, pick, card = [row[i] for i in fields]
        picks = drafts.setdefault((draft, event, wins, losses), {})
        turn = int(pack) * PACK_SIZE + int(pick)
        if turn in picks or turn >= PACKS * PACK_SIZE:
            raise ValueError(f"手番が重複または範囲外です: {draft} {turn}")
        picks[turn] = ids[card]
        seen.setdefault(draft, {})[turn] = [i for i, n in enumerate(rest[:len(names)]) if n != "0" for _ in range(int(n))]
        players[draft] = [rest[i] for i in player_at]
    if len({key[0] for key in drafts}) != len(drafts):
        raise ValueError("同じドラフトの種別または戦績が行によって異なります")
    stats, packs = Counter(), []
    for (draft, event, _, _), picks in drafts.items():
        problem = check(picks, seen[draft])
        if problem:
            stats[f"packs から除いたドラフト（{problem}）"] += 1
            continue
        turns = range(PACKS * PACK_SIZE)
        packs.append((draft, event, join(picks[t] for t in turns), "|".join(join(seen[draft][t]) for t in turns)))
    stats["ピック記録が42手に満たないドラフト"] = sum(len(p) != PACKS * PACK_SIZE for p in drafts.values())
    return names, {"packs": packs, "drafts": [(*key, *players[key[0]], join(p[t] for t in sorted(p))) for key, p in drafts.items()]}, stats, {}


def parse_game(lines):
    reader = csv.reader(lines)
    header = next(reader)
    # デッキとサイドボードはカードごとに交互に並ぶ。
    names = [key.removeprefix("deck_") for key in header if key.startswith("deck_")]
    deck_at = [header.index("deck_" + n) for n in names]
    side_at = [header.index("sideboard_" + n) for n in names]
    seen_at = [[header.index(prefix + n) for n in names] for prefix in ("opening_hand_", "drawn_")]
    fields = [header.index(k) for k in ("draft_id", "build_index", "match_number", "game_number", "on_play", "won",
                                        "main_colors", "splash_colors")]
    flag = {"True": 1, "False": 0}
    decks, colors, pools, games = {}, {}, {}, []
    for row in reader:
        if len(row) != len(header):
            raise ValueError(f"列数が不正です: {reader.line_num}行目")
        draft, build, match, game, on_play, won, main, splash = [row[i] for i in fields]
        cards = [i for i, at in enumerate(deck_at) if row[at] != "0" for _ in range(int(row[at]))]
        used = set(cards)
        seen = [join(i for i in sorted(used) for _ in range(int(row[at[i]]))) for at in seen_at]
        games.append((draft, build, match, game, flag[on_play], flag[won], *seen))
        colors.setdefault((draft, build), Counter())[main, splash] += 1
        if decks.setdefault((draft, build), cards) != cards:
            raise ValueError(f"同じ build_index でデッキが異なります: {draft} {build}")
        if (draft, build) not in pools:
            pools[draft, build] = Counter(cards) + Counter(
                {i: int(row[at]) for i, at in enumerate(side_at) if row[at] != "0"})
    if len({g[:4] for g in games}) != len(games):
        raise ValueError("試合が重複しています")
    # 色は17Landsが試合ごとに付けた値。まれに同じデッキで揺れるため最多の値を使う。
    rows = [(*key, *colors[key].most_common(1)[0][0], join(cards)) for key, cards in decks.items()]
    stats = Counter({"試合によって色の値が異なるデッキ": sum(len(c) > 1 for c in colors.values())})
    return names, {"decks": rows, "games": games}, stats, pools


def load(source):
    (kind, name), sha256 = source
    path = download(kind, name, sha256)
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        return (parse_draft if kind == "draft" else parse_game)(stream)


def write(table, rows):
    path = OUT / f"{table}.csv.gz"
    with path.open("wb") as raw, gzip.GzipFile("", "wb", mtime=0, fileobj=raw) as packed, \
            io.TextIOWrapper(packed, encoding="utf8", newline="") as text:
        writer = csv.writer(text, lineterminator="\n")
        writer.writerow(HEADERS[table])
        writer.writerows(rows)
    print(f"{path.relative_to(ROOT)}: {len(rows):,}行, {path.stat().st_size:,} bytes")


def main():
    with ProcessPoolExecutor(len(FILES)) as pool:
        results = list(pool.map(load, FILES.items()))
    names = results[0][0]
    if any(r[0] != names for r in results):
        raise ValueError("ファイル間でカード一覧が異なります")
    tables = {t: [row for _, tabs, *_ in results for row in tabs.get(t, ())] for t in HEADERS}
    stats, pools = Counter(), {}
    for _, _, counts, decks in results:
        stats.update(counts)
        pools.update(decks)

    drafts = {row[0]: Counter(map(int, row[-1].split())) for row in tables["drafts"]}
    if len(drafts) != len(tables["drafts"]) or not {draft for draft, _ in pools} <= drafts.keys():
        raise ValueError("ドラフトが重複しているか、対応するドラフトのない試合があります")
    basics = {names.index(n) for n in BASICS}
    for (draft, _), pool in pools.items():
        # 基本土地は自由に追加できるので照合しない。
        differ = {i for i in pool.keys() | drafts[draft].keys() if pool[i] != drafts[draft][i]} - basics
        stats["デッキ+サイドボードがピックと一致しないデッキ"] += bool(differ)

    # packs の行の順は最高デッキの卓の番号になる。元CSVは時刻順なので、draft_id の順に並べ替えて時期の偏りをなくす。
    tables["packs"].sort()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "cards.txt").write_text("\n".join(names) + "\n", encoding="utf8", newline="\n")
    for table, rows in tables.items():
        write(table, rows)
    for label, count in stats.items():
        print(f"{label}: {count:,}")


if __name__ == "__main__":
    main()
