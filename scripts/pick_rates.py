"""17Lands のドラフトで、パックにあったカードをプレイヤーが取った割合を、ラウンド内の手番ごとに数える。Python 3.11+"""
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip

from fetch_trk import FILES, OUT, PACK_SIZE, ROOT, block, download

MIN_SEEN = 30  # 手番ごとの割合は、パックにあった回数がこれ未満なら空欄にする
HEADER = ("id", "name", "seen", "taken", "rate", *(f"p{k + 1}" for k in range(PACK_SIZE)))


def count(source):
    """カードごと・ラウンド内の手番ごとの、パックにあった回数（複数枚でも1回）と取った回数。"""
    (kind, name), sha256 = source
    with gzip.open(download(kind, name, sha256), "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        pack_at, names = block(header, "pack_card_")
        pick_at, turn_at = header.index("pick"), header.index("pick_number")
        ids = {n: i for i, n in enumerate(names)}
        seen = [[0] * PACK_SIZE for _ in names]
        taken = [[0] * PACK_SIZE for _ in names]
        skipped = 0
        for row in reader:
            pack = [i for i, n in enumerate(row[pack_at:pack_at + len(names)]) if n != "0"]
            card, turn = ids.get(row[pick_at]), int(row[turn_at])
            if card not in pack:
                skipped += 1
                continue
            for i in pack:
                seen[i][turn] += 1
            taken[card][turn] += 1
    return names, seen, taken, skipped


def rows(names, seen, taken):
    for i, name in enumerate(names):
        total = sum(seen[i])
        rate = [f"{t / s:.4f}" if s >= MIN_SEEN else "" for s, t in zip(seen[i], taken[i])]
        yield i, name, total, sum(taken[i]), f"{sum(taken[i]) / total:.4f}" if total else "", *rate


def main():
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(count, [item for item in FILES.items() if item[0][0] == "draft"]))
    names = (OUT / "cards.txt").read_text(encoding="utf8").splitlines()
    if any(r[0] != names for r in results):
        raise ValueError("カード一覧が cards.txt と異なります")
    seen, taken = ([[sum(c) for c in zip(*(r[k][i] for r in results))] for i in range(len(names))] for k in (1, 2))
    path = OUT / "pick_rates.csv"
    with path.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(rows(names, seen, taken))
    print(f"{path.relative_to(ROOT)}: {len(names)}行, 選択 {sum(map(sum, taken)):,}回"
          f"（パックに取ったカードがない行 {sum(r[3] for r in results):,}行を除外）")


if __name__ == "__main__":
    main()
