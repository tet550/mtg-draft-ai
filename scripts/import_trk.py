"""Rebuild the TRK Premier Draft pack bank with Python 3.11+."""
import csv
import gzip
import hashlib
from pathlib import Path
import struct
from urllib.request import urlretrieve

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "https://data.17landscapes.com/analysis_data/draft_data/draft_data_public.TRK.PremierDraftCombined.csv.gz"
SHA256 = "88cce6cc81d87c1ae9920a83fd0dd82999ac54fc527cbfd16e05e6cf6d947fff"


def extract(stream):
    reader = csv.reader(stream)
    header = next(reader)
    columns = [(i, key.removeprefix("pack_card_")) for i, key in enumerate(header)
               if key.startswith("pack_card_")]
    names = [name for _, name in columns]
    if not names or len(names) != len(set(names)):
        raise ValueError("Invalid pack_card_ columns")
    fields = [header.index(k) for k in
              ("expansion", "event_type", "pick_number", "draft_id", "pack_number")]
    seen = set()
    records = bytearray()
    rejected = 0
    for row in reader:
        if len(row) != len(header):
            raise ValueError(f"Invalid CSV row {reader.line_num}")
        if row[fields[2]] != "0" or row[fields[1]] != "PremierDraft" or row[fields[0]] != "TRK":
            continue
        key = (row[fields[3]], row[fields[4]])
        if not key[0] or key[1] not in {"0", "1", "2"} or key in seen:
            raise ValueError(f"Invalid or duplicate opening at row {reader.line_num}")
        ids = [card for card, (i, _) in enumerate(columns) if row[i] != "0"
               for _ in range(int(row[i]))]
        if len(ids) != 14:
            rejected += 1
            continue
        seen.add(key)
        records.extend(struct.pack("<14H", *ids))
    if not records:
        raise ValueError("No valid openings")
    print(f"{len(seen)} packs, {len(names)} names, {rejected} incomplete openings excluded")
    return names, records


if __name__ == "__main__":
    raw = ROOT / "data/raw/trk.csv.gz"
    if not raw.exists():
        raw.parent.mkdir(parents=True, exist_ok=True)
        urlretrieve(SOURCE, raw)
    with raw.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise SystemExit("Source changed. Check the release before updating the pinned SHA256.")
    with gzip.open(raw, "rt", encoding="utf-8-sig", newline="") as stream:
        names, records = extract(stream)
    out = ROOT / "data/trk"
    out.mkdir(parents=True, exist_ok=True)
    (out / "cards.txt").write_text("\n".join(names) + "\n", encoding="utf8", newline="\n")
    (out / "packs.bin").write_bytes(records)
