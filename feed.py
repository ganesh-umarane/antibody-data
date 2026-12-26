"""Real flight data as daily batches."""
import csv
import gzip
from collections import defaultdict
from pathlib import Path


def days(path=Path(__file__).with_name("data") / "flights.csv.gz"):
    out = defaultdict(list)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["flight_date"]].append({k: v or None for k, v in r.items()})
    return dict(sorted(out.items()))
