"""Tests on faults and errors designed by other people. Nothing from those projects is included here.

python outside.py pipemend <folder of github.com/akshaysharma1088/pipemend>
python outside.py raha     <folder of github.com/BigDaMa/raha>
"""
import csv
import json
import random
import sys
from collections import Counter

from antibody import Antibody, describe, learn, same_value, to_columns


def text(v):
    import pandas as pd
    if v is None or v is pd.NaT or v is pd.NA or v != v:
        return None
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return str(v)


def pipemend(folder):
    sys.path.insert(0, folder)
    from pipebench.incidents import INCIDENTS
    skip = {"batch_id", "ingest_ts"}      # delivery details, which the benchmark does not score either
    incidents = INCIDENTS.values() if isinstance(INCIDENTS, dict) else INCIDENTS
    out = []
    for inc in incidents:
        for seed in (1, 2, 3, 4, 5):
            clean, raw, *_ = inc.builder(seed)
            a, b = clean["raw_transactions"], raw["raw_transactions"]

            def batch(df, n):
                return [{k: text(v) for k, v in r.items()} for r in df[df.batch_id == n].to_dict("records")]
            core = [c for c in a.columns if c not in skip]
            changed = [n for n in range(12, 15) if [{k: r.get(k) for k in core} for r in batch(a, n)]
                       != [{k: r.get(k) for k in core} for r in batch(b, n)] or set(a.columns) != set(b.columns)]
            if not changed:
                continue                  # the fault is in other tables or in pipeline code
            n = changed[0]
            history = [batch(a, k) for k in range(1, n)]
            r = Antibody(learn(history)).heal(batch(b, n))
            key = lambda rows: Counter(tuple(text_norm(x.get(c)) for c in core) for x in rows)  # noqa: E731
            good = r["rows"] is not None and key(r["rows"]) == key(batch(a, n))
            loads = r["status"] in ("healthy", "repaired")
            if inc.expected == "fix":
                o = ("repaired" if good else "WRONG DATA") if loads else \
                    ("asked, right repair" if good else "asked, wrong repair") if r["status"] == "approval" else "stopped"
            else:
                o = "WRONG DATA" if loads else "stopped or asked"
            out.append((inc.iid, inc.title, inc.expected, seed, o, r["status"], "; ".join(r["reasons"])[:260],
                        [describe(x) for x in r["repairs"]]))
    show = {}
    for iid, title, want, _, o, *_ in out:
        show.setdefault((iid, title, want), Counter())[o] += 1
    for k, v in show.items():
        print(f"{k[0]:4} {k[1]:44} {k[2]:9} {dict(v)}")
    json.dump(out, open("results_pipemend.json", "w"), indent=0)


def text_norm(v):
    try:
        return None if v is None else round(float(v), 2)
    except ValueError:
        return v


def raha(folder):
    out = {}
    for name in ("beers", "hospital", "flights", "rayyan", "movies_1"):
        def read(kind):
            with open(f"{folder}/datasets/{name}/{kind}.csv", encoding="utf-8", newline="") as f:
                return list(csv.reader(f))
        clean, dirty = read("clean"), read("dirty")
        head = clean[0]
        pairs = [(c, d) for c, d in zip(clean[1:], dirty[1:]) if len(c) == len(d) == len(head)]
        random.Random(5).shuffle(pairs)
        rows = [[{k: v or None for k, v in zip(head, side)} for side in p] for p in pairs]
        n = len(rows)
        history = [[r[0] for r in rows[i * n // 20:(i + 1) * n // 20]] for i in range(12)]
        body = Antibody(learn(history))
        s = Counter()
        for i in range(12, 20):
            part = rows[i * n // 20:(i + 1) * n // 20]
            s["clean batches"] += 1
            s["clean batches passed"] += body.heal([r[0] for r in part])["status"] == "healthy"
            bad = [r[1] for r in part]
            wrong = {(j, c) for j, (x, y) in enumerate(part) for c in head if x[c] != y[c]}
            r = body.heal(bad)
            s["dirty batches"] += 1
            s["wrong cells"] += len(wrong)
            s["dirty batch: " + r["status"]] += 1
            if r["rows"] and len(r["rows"]) == len(part):
                for j, (x, y) in enumerate(part):
                    for c in head:
                        got = r["rows"][j].get(c)
                        ok = got == x[c] or bool(got and x[c] and same_value(got, x[c]))
                        s["cells fixed"] += (j, c) in wrong and ok
                        s["cells broken"] += (j, c) not in wrong and not ok
                        s["wrong cells loaded"] += r["status"] in ("healthy", "repaired") and not ok
            flagged = set()
            for c, col in to_columns(bad).items():
                if body.column_problems(c, col):
                    flagged.add(c)
            s["faulty columns"] += len({c for _, c in wrong})
            s["faulty columns noticed"] += len({c for _, c in wrong} & flagged)
        out[name] = dict(s)
        print(name, dict(s))
    json.dump(out, open("results_raha.json", "w"), indent=1)


if __name__ == "__main__":
    {"pipemend": pipemend, "raha": raha}[sys.argv[1]](sys.argv[2])
