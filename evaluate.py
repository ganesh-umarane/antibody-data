"""Judge both versions on real days with injected faults.

python evaluate.py dev 19     Feb-Jun, used while building
python evaluate.py test 4     Aug-Dec, held out
python evaluate.py fresh 8    other Aug-Dec days, for the final version
python evaluate.py quiet      every untouched Aug-Dec day: how many false alarms?
"""
import json
import random
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

import antibody
from faults import FIX, STOP, stale
from feed import days

sys.path.insert(0, "tests")
import prototype  # noqa: E402

DAYS = days()
NAMES = list(DAYS)


def norm(v):
    try:
        return None if v is None else round(float(v), 2)
    except ValueError:
        return v


def same(a, b):
    def key(rows):
        return Counter(tuple(norm(r.get(c)) for c in sorted(r)) for r in rows)
    return a is not None and a and b and set(a[0]) == set(b[0]) and key(a) == key(b)


def typed(rows):
    out = []
    for r in rows:
        q = {}
        for k, v in r.items():
            x = antibody.num(v) if v else None
            q[k] = v if x is None else int(x) if x % 1 == 0 else x
        out.append(q)
    return out


def judge(status, rows, truth, fixable):
    loads = status in ("healthy", "repaired", "remembered")
    if fixable:
        good = same(rows, truth) if rows is not None else False
        if loads:
            return "repaired" if good else "WRONG DATA"
        if status in ("approval", "proposed"):
            return "asked, right repair" if good else "asked, wrong repair"
        return "stopped"
    return "WRONG DATA" if loads else "stopped or asked"


def one_day(i):
    history = [DAYS[n] for n in NAMES[i - 28:i]]
    clean, out = DAYS[NAMES[i]], []
    new = antibody.Antibody(antibody.learn(history))
    old = prototype.learn([r for d in history[-10:] for r in typed(d)])
    cases = [("untouched real day", None, clean)]
    for group, fixable in ((FIX, True), (STOP, False)):
        for name, f in group.items():
            cases.append((name, fixable, f([dict(r) for r in clean], random.Random(f"{name}{i}"))))
    cases.append(("yesterday's file sent again", False, stale(clean, None, history)))
    for name, fixable, bad in cases:
        r = new.heal(bad)
        if r["certificate"]:
            assert antibody.verify(bad, r["certificate"], new.contract)
        o = prototype.Antibody(old).heal(typed(bad))
        if fixable is None:
            a, b = ("passed" if x["status"] == "healthy" else "false alarm" if x["status"] not in
                    ("repaired", "remembered") else "WRONG DATA" for x in (r, o))
        else:
            a, b = judge(r["status"], r["rows"], clean, fixable), judge(o["status"], o["rows"], clean, fixable)
        why = "" if a in ("repaired", "passed", "stopped or asked") else "; ".join(r["reasons"])[:300]
        out.append((NAMES[i], name, fixable, a, b, why, [antibody.describe(x) for x in r["repairs"]]))
    return out


def quiet_day(i):
    body = antibody.Antibody(antibody.learn([DAYS[n] for n in NAMES[i - 28:i]]))
    r = body.heal(DAYS[NAMES[i]])
    return NAMES[i], r["status"], r["reasons"]


if __name__ == "__main__":
    if sys.argv[1] == "quiet":
        with Pool(2) as pool:
            out = pool.map(quiet_day, range(212, 365), chunksize=4)
        print(Counter(s for _, s, _ in out), *[x for x in out if x[1] != "healthy"], sep="\n")
        json.dump(out, open("results_quiet.json", "w"), indent=0)
        sys.exit()
    part, every = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1
    span = range(31, 181, every) if part == "dev" else range(214 if part == "fresh" else 212, 365, every)
    with Pool(2) as pool:
        results = [x for d in pool.imap(one_day, span) for x in d]
    table = {"antibody": defaultdict(Counter), "prototype": defaultdict(Counter)}
    for _, name, _, a, b, _, _ in results:
        table["antibody"][name][a] += 1
        table["prototype"][name][b] += 1
    for name in dict.fromkeys(x[1] for x in results):
        print(f"{name:44}{dict(table['antibody'][name])!s:62}{dict(table['prototype'][name])}")
    with open(f"results_{part}.json", "w") as f:
        json.dump({"days": len(span), "table": table, "cases": results}, f, indent=0)
