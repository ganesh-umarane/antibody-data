"""Ways a feed breaks. FIX: the true data can be recovered. STOP: it cannot, so loading is wrong."""


def rename(rows, **names):
    return [{names.get(k, k): v for k, v in r.items()} for r in rows]


def change(rows, col, f, rng=None, share=1):
    return [{**r, col: f(r[col]) if r[col] is not None and (share == 1 or rng.random() < share) else r[col]}
            for r in rows]


def swap(rows, a, b):
    return [{**r, a: r[b], b: r[a]} for r in rows]


def km(v):
    return f"{float(v) * 1.609344:.1f}"


def dmy(v):
    y, m, d = v.split("-")
    return f"{d}/{m}/{y}"


def repeat(rows, rng, share=0.05):
    out = rows + [dict(r) for r in rng.sample(rows, max(1, int(len(rows) * share)))]
    rng.shuffle(out)
    return out


def placeholders(rows, rng):
    return [{k: "N/A" if v is None else v for k, v in r.items()} for r in rows]


def lookalike(rows, rng):
    out = []
    for r in rows:
        t = r["dep_time"]
        if t is not None:
            m = (int(t) // 100 * 60 + int(t) % 100 + rng.randint(9, 25)) % 1440
            t = str(m // 60 * 100 + m % 60)
        out.append({("wheels_off" if k == "dep_time" else k): (t if k == "dep_time" else v) for k, v in r.items()})
    return out


def conflicting(rows, rng):
    extra = [{**r, "air_time": str(int(r["air_time"]) + rng.randint(3, 30))}
             for r in rng.sample([r for r in rows if r["air_time"]], 30)]
    return rows + extra


def stale(rows, rng, history):
    return [dict(r) for r in history[-1]]


def three_part(rows, rng):
    rows = change(rows, "distance", lambda v: f"{float(v) * 1.609344:,.1f} km")
    return repeat(rename(rows, distance="dist"), rng)


FIX = {
    "column renamed (time)": lambda r, g: rename(r, dep_time="departure_time"),
    "column renamed (category)": lambda r, g: rename(r, carrier="airline"),
    "two similar columns renamed": lambda r, g: rename(r, dep_time="t1", sched_dep_time="t2"),
    "miles became km": lambda r, g: change(r, "distance", km),
    "km in 40% of rows": lambda r, g: change(r, "distance", km, g, 0.4),
    "numbers became text with units": lambda r, g: change(r, "distance", lambda v: f"{int(v):,} mi"),
    "date format switched": lambda r, g: change(r, "flight_date", dmy),
    "codes in messy case": lambda r, g: change(r, "dest", lambda v: f" {v.lower()} "),
    "some rows sent twice": repeat,
    "blanks sent as N/A": placeholders,
    "two columns swapped (codes)": lambda r, g: swap(r, "origin", "dest"),
    "two columns swapped (times)": lambda r, g: swap(r, "dep_time", "arr_time"),
    "minutes became seconds": lambda r, g: change(r, "dep_delay", lambda v: str(int(v) * 60)),
    "minutes became hours, no cross-check": lambda r, g: change(r, "air_time", lambda v: f"{int(v) / 60:.4f}"),
    "renamed + km text + repeats": three_part,
}
STOP = {
    "file cut short": lambda r, g: r[:int(len(r) * 0.45)],
    "column removed": lambda r, g: [{k: v for k, v in x.items() if k != "distance"} for x in r],
    "column replaced by a look-alike": lookalike,
    "same flights sent with different values": conflicting,
    "meaning changed (delay only after 15 min)":
        lambda r, g: change(r, "dep_delay", lambda v: str(max(0, int(v) - 15))),
    "values scrambled between rows": lambda r, g: [
        {**x, "distance": v} for x, v in zip(r, g.sample([x["distance"] for x in r], len(r)))],
}
