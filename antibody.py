"""Antibody 2: repairs a broken data feed only when independent evidence supports the repair.

learn(batches)          -> contract, from healthy past batches (oldest first)
Antibody(contract).heal(rows) -> result with a status:
    healthy   nothing wrong                                   safe to load
    repaired  one repair fits and separate evidence backs it  safe to load
    approval  one repair fits, but only a person can confirm  do not load yet
    stopped   nothing fits, or several repairs do             do not load
verify(rows, certificate, contract) -> replays a repair and checks its fingerprints

A batch is a list of dicts. Values are text, as read from a CSV file, or None. Standard library only.
"""
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from itertools import combinations, permutations, product

MARGIN = 1.0            # how far outside the range seen in history a measure may go
NULLS = {"", "n/a", "na", "null", "none", "nan", "-", "--", "?", "nil", "#n/a"}
NUMBER = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")
FORMATS = ["%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ",
           "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y", "%Y/%m/%d", "%Y%m%d",
           "%d/%m/%y", "%m/%d/%y", "%d %b %Y", "%b %d, %Y", "%d %B %Y",
           "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M",
           "epoch s", "epoch ms"]
SCALES = {  # name: (multiply by, then add)
    "divide by 100": (0.01, 0), "multiply by 100": (100, 0),
    "divide by 1000": (0.001, 0), "multiply by 1000": (1000, 0),
    "km to miles": (1 / 1.609344, 0), "miles to km": (1.609344, 0),
    "kg to lb": (2.2046226, 0), "lb to kg": (1 / 2.2046226, 0),
    "metres to feet": (1 / 0.3048, 0), "feet to metres": (0.3048, 0),
    "seconds to minutes": (1 / 60, 0), "minutes to seconds": (60, 0),
    "hours to days": (1 / 24, 0), "days to hours": (24, 0),
    "Celsius to Fahrenheit": (1.8, 32), "Fahrenheit to Celsius": (5 / 9, -160 / 9),
    "flip the sign": (-1, 0)}


# ------------------------------------------------------------------ basics
def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def to_columns(rows):
    names = list(dict.fromkeys(k for r in rows for k in r))
    return {c: tuple(None if r.get(c) is None else str(r.get(c)) for r in rows) for c in names}


def to_rows(cols):
    names = list(cols)
    return [dict(zip(names, vals)) for vals in zip(*cols.values())]


@lru_cache(maxsize=500_000)
def num(v):
    return float(v) if v is not None and NUMBER.match(v) else None


@lru_cache(maxsize=4096)
def nums(col):
    return tuple(num(v) for v in col)


@lru_cache(maxsize=200_000)
def read_time(v, fmt):
    """Seconds since 1970, or None."""
    try:
        if fmt.startswith("epoch"):
            if not re.fullmatch(r"\d{9,13}", v):
                return None
            t = int(v) / (1000 if fmt.endswith("ms") else 1)
            return t if t < 4_102_444_800 else None      # later than the year 2100 is not a date
        return datetime.strptime(v, fmt).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def write_time(t, fmt):
    if fmt.startswith("epoch"):
        return str(int(t * (1000 if fmt.endswith("ms") else 1)))
    return datetime.fromtimestamp(t, timezone.utc).strftime(fmt)


def shape(v):
    v = re.sub(r"[A-Z]+", "A", v)
    v = re.sub(r"[a-z]+", "a", v)
    return re.sub(r"\d+", "9", v)


def plain(v):
    return re.sub(r"[\W_]+", "", v).casefold()


def close(a, b):
    return abs(a - b) <= max(0.011, abs(b) * 0.002)


def minutes(v):
    """Read a clock time such as 1745 as minutes after midnight."""
    return None if v is None or v < 0 or v > 2400 or v % 100 > 59 or v % 1 else (v // 100 * 60 + v % 100)


def limits(values, floor, name=""):
    lo, hi = min(values), max(values)
    if name in ("readable", "shaped") and lo == 1:
        return [1, 1]                       # never once broken in history, so no slack
    pad = MARGIN * max(hi - lo, floor)
    if name in ("first", "last") and lo > 0:
        return [min(lo, 1), hi + pad]       # time has always moved forward
    return [lo - pad, hi + pad]


def least(rates):
    """The lowest acceptable share of rows that obey a rule."""
    return min(rates) - max(0.005, max(rates) - min(rates))


# ------------------------------------------------------------------ learning
def measures(col, p):
    """Numbers that describe one column of one batch. Each is compared with its range in history."""
    n = len(col)
    full = [v for v in col if v is not None]
    out = {"missing": 1 - len(full) / n}
    if not full:
        return out
    if p["kind"] == "number":
        x = sorted(v for v in nums(col) if v is not None)
        out["readable"] = len(x) / len(full)
        if x:
            out.update(low=x[len(x) // 10], middle=x[len(x) // 2], high=x[len(x) * 9 // 10],
                       whole=sum(v % 1 == 0 for v in x) / len(x), negative=sum(v < 0 for v in x) / len(x))
    elif p["kind"] == "time":
        t = [read_time(v, p["format"]) for v in full]
        good = [v for v in t if v is not None]
        out["readable"] = len(good) / len(full)
        if good:
            out.update(first=min(good), last=max(good))
    else:
        known = p["values_set"]
        out["known"] = sum(v in known for v in full) / len(full)
        out["shaped"] = sum(shape(v) in p["shapes_set"] for v in full) / len(full)
        out["distinct"] = len(set(full)) / len(full)
    return out


def kind_of(values):
    if all(NUMBER.match(v) for v in values):
        padded = any(re.match(r"^0\d", v) for v in values)
        if not padded and not all(read_time(v, "epoch s") or read_time(v, "epoch ms") for v in values):
            return {"kind": "number", "decimals": max(len(v.partition(".")[2]) for v in values)}
        if padded:
            return {"kind": "text"}
    for f in FORMATS:
        if all(read_time(v, f) is not None for v in values):
            return {"kind": "time", "format": f}
    few = len(set(values)) <= 60 and len(set(values)) / len(values) < 0.2
    return {"kind": "category" if few else "text"}


def learn_column(cols):
    values = [v for c in cols for v in c if v is not None]
    if not values:
        return {"kind": "empty", "limits": {}}
    p = kind_of(values)
    if p["kind"] in ("category", "text"):
        p["values"], p["shapes"] = sorted(set(values)), sorted(set(map(shape, values)))
        widths = {len(v) for v in values}
        p["width"] = widths.pop() if len(widths) == 1 and all(v.isdigit() for v in values) else 0
    # Measure each later batch against only what came before it, as in real use.
    start, history = max(1, len(cols) // 2), defaultdict(list)
    if p["kind"] in ("category", "text"):
        seen = Counter(v for c in cols[:start] for v in c if v is not None)
        shapes = set(map(shape, seen))
        for c in cols[start:]:
            for k, v in measures(c, {**p, "values_set": seen, "shapes_set": shapes}).items():
                history[k].append(v)
            seen.update(v for v in c if v is not None)
            shapes.update(shape(v) for v in c if v is not None)
        p["limits"] = {k: limits(v, 0.1 if k == "distinct" and min(v) < 0.95 else 0.02, k) for k, v in history.items()}
        return p
    last = None
    for c in cols:
        for k, v in measures(c, p).items():
            if k in ("first", "last"):
                if last is not None:
                    history[k].append(v - last)
            else:
                history[k].append(v)
        t = [read_time(v, p["format"]) for v in c if v] if p["kind"] == "time" else []
        last = max([last or 0] + [v for v in t if v is not None]) if t else last
    size = abs(sorted(history.get("middle", [0]))[len(history.get("middle", [0])) // 2])
    spread = (sum(history["high"]) - sum(history["low"])) / len(history["high"]) if history.get("high") else 0
    floors = {"low": 0.05 * spread + 1e-9, "middle": 0.05 * spread + 0.01 * size + 1e-9,
              "high": 0.05 * spread + 0.01 * size + 1e-9, "first": 86400, "last": 86400}
    p["limits"] = {k: limits(v, floors.get(k, 0.02), k) for k, v in history.items()}
    p["latest"] = last
    return p


RELATIONS = {
    "{a} + {b} = {c}": lambda a, b, c: close(a + b, c),
    "{a} × {b} = {c}": lambda a, b, c: abs(a * b - c) <= max(0.011, abs(c) * 0.005),
    "clock {a} + {b} minutes = clock {c}": lambda a, b, c: None not in (minutes(a), minutes(c))
    and (minutes(a) + b - minutes(c)) % 1440 < 0.5,
}


def relation_rate(cols, form, a, b, c):
    f = RELATIONS[form]
    rows = [r for r in zip(nums(cols[a]), nums(cols[b]), nums(cols[c])) if None not in r]
    return sum(f(*r) for r in rows) / len(rows) if len(rows) >= 10 else None


def learn_relations(batches, columns):
    names = [c for c, p in columns.items() if p["kind"] == "number"]
    out, sample = [], {c: tuple(v for b in batches[-3:] for v in b[c][:200]) for c in names}
    for a, b, c in permutations(names, 3):
        for form in RELATIONS:
            if a > b and not form.startswith("clock"):
                continue
            rate = relation_rate(sample, form, a, b, c)
            if rate is None or rate < 0.97:
                continue
            x, y, z = nums(sample[a]), nums(sample[b]), nums(sample[c])
            varied = sum(p not in (0, None) and q not in (0, None) for p, q in zip(x, y)) / len(x)
            if varied < 0.2 or len(set(z)) < 5 or ("×" in form and (len(set(x)) < 2 or len(set(y)) < 2)):
                continue
            rates = [r for r in (relation_rate(q, form, a, b, c) for q in batches) if r is not None]
            if len(rates) >= 3 and min(rates) > 0.9:
                out.append({"form": form, "a": a, "b": b, "c": c, "least": least(rates)})
    return out


@lru_cache(maxsize=500_000)
def same_value(a, b):
    x, y = num(a) if a else None, num(b) if b else None
    return close(x, y) if x is not None and y is not None else a == b


def key_of(cols, keys, i):
    k = tuple(cols[c][i] for c in keys)
    return None if None in k else "\x1f".join(k)


def lookup_rate(cols, rule, table):
    hit = good = 0
    col = cols[rule["to"]]
    for i, v in enumerate(col):
        k = key_of(cols, rule["keys"], i)
        if v is not None and k in table:
            hit += 1
            good += same_value(v, table[k])
    return (good / hit if hit >= 5 else None), hit


def learn_lookups(batches, columns):
    """Find columns that are fixed by others, e.g. origin + dest decides distance."""
    names = [c for c, p in columns.items() if p["kind"] in ("category", "text") and len(p["values"]) > 1]
    targets = [c for c, p in columns.items() if p["kind"] in ("category", "text", "number")]
    half, found = max(1, len(batches) // 2), []
    for size in (1, 2):
        for keys in combinations(names, size):
            for to in targets:
                if to in keys or any(set(f["keys"]) < set(keys) and f["to"] == to for f in found):
                    continue
                votes = defaultdict(Counter)
                for b in batches[:half]:
                    for i, v in enumerate(b[to]):
                        k = key_of(b, keys, i)
                        if k and v is not None:
                            votes[k][v] += 1
                total = sum(sum(v.values()) for v in votes.values())
                if len(votes) < 2 or total < 3 * len(votes):
                    continue
                table = {k: v.most_common(1)[0][0] for k, v in votes.items()}
                if len(set(table.values())) < 2 or sum(v.most_common(1)[0][1] for v in votes.values()) < 0.98 * total:
                    continue
                rule = {"keys": list(keys), "to": to}
                rates = [lookup_rate(b, rule, table) for b in batches[half:]]
                rates = [r for r, hit in rates if r is not None]
                if len(rates) < 2 or min(rates) < 0.95:
                    continue
                for b in batches[half:]:
                    for i, v in enumerate(b[to]):
                        k = key_of(b, keys, i)
                        if k and v is not None:
                            votes[k][v] += 1
                found.append({**rule, "least": least(rates),
                              "table": {k: v.most_common(1)[0][0] for k, v in votes.items()}})
    return found


def learn_key(batches, columns):
    """The smallest set of columns that never repeats within a batch."""
    names = [c for c, p in columns.items() if p["limits"].get("missing", [0, 1])[1] < 0.05]
    for size in (1, 2, 3, 4):
        fits = []
        for keys in combinations(names, size):
            if all(len(set(zip(*(b[k] for k in keys)))) == len(b[keys[0]]) for b in reversed(batches)):
                fits.append(keys)
        if fits:   # prefer identifiers over measurements
            return list(min(fits, key=lambda ks: sum(columns[k]["kind"] == "number" for k in ks)))
    return []


def learn(batches):
    if len(batches) < 5:
        raise ValueError("learn() needs at least 5 healthy batches")
    data = [to_columns(b) for b in batches]
    names = list(data[-1])
    if any(set(b) != set(names) for b in data):
        raise ValueError("healthy batches must share the same columns")
    columns = {c: learn_column([b[c] for b in data]) for c in names}
    sizes = [len(b) for b in batches]
    repeats = [1 - len(set(zip(*b.values()))) / n for b, n in zip(data, sizes)]
    return {"columns": columns, "relations": learn_relations(data, columns),
            "lookups": learn_lookups(data, columns),
            "key": learn_key(data, columns),
            "rows": [min(sizes) * 0.6, max(sizes) * 1.5], "repeats": max(repeats) + 0.001}


# ------------------------------------------------------------------ repairs
def clean_number(v, comma):
    neg = v.strip().startswith("(") and v.strip().endswith(")")
    s = re.sub(r"[^\d.,\-]", "", re.sub(r"[A-Za-z]+[-.]?", "", v)).strip(".,")
    if comma == "decimal":     # 1.234,50 is possible; 1,234.50 and 45.30 are not
        if not re.fullmatch(r"-?\d{1,3}(\.\d{3})*,\d+|-?\d+,\d+|-?\d{1,3}(\.\d{3})+|-?\d+", s):
            return v
        s = s.replace(".", "").replace(",", ".")
    s = re.sub(r"^(-?)0+(?=\d)", r"\1", s.replace(",", ""))
    return ("-" if neg else "") + s if NUMBER.match(s) else v


@lru_cache(maxsize=1_000_000)
def scale(v, name, decimals):
    x = num(v) if v is not None else None
    if x is None:
        return v
    m, add = SCALES[name]
    y = round(x * m + add, decimals)
    return str(int(y)) if decimals == 0 or y == int(y) else f"{y:.{decimals}f}".rstrip("0")


def fix_column(col, op, p):
    kind = op["op"]
    if kind == "blank":
        return tuple(None if v is not None and v.strip().casefold() in NULLS else v for v in col)
    if kind == "number":
        return tuple(v if v is None or NUMBER.match(v) else clean_number(v, op["comma"]) for v in col)
    if kind == "scale":
        return tuple(scale(v, op["how"], p["decimals"]) for v in col)
    if kind == "time":
        def f(v):
            t = read_time(v, op["format"]) if v else None
            if v and read_time(v, p["format"]) is not None and op["format"] not in p.get("alike", []) and not op["all"]:
                return v
            return v if t is None else write_time(t, p["format"])
        return tuple(map(f, col))
    if kind == "known":
        table = defaultdict(set)
        for v in p["values"]:
            table[plain(v)].add(v)
        known = set(p["values"])
        return tuple(next(iter(table[plain(v)])) if v is not None and v not in known
                     and len(table.get(plain(v), ())) == 1 else v for v in col)
    if kind == "text":
        f = {"trim": str.strip, "upper": lambda v: v.strip().upper(), "lower": lambda v: v.strip().lower(),
             "zeros": lambda v: v.zfill(p["width"]) if v.isdigit() else v}[op["how"]]
        return tuple(None if v is None else f(v) for v in col)
    raise ValueError(kind)


def expected(cols, contract, c):
    """What separate evidence says each value of column c should be, where it says anything."""
    out = [None] * len(cols[c])
    for r in contract["lookups"]:
        if r["to"] == c and all(k in cols for k in r["keys"]):
            for i in range(len(out)):
                out[i] = out[i] or r["table"].get(key_of(cols, r["keys"], i))
    return out


def apply(cols, op, contract):
    """Return repaired copies. The input is never changed."""
    kind, c = op["op"], op.get("column")
    if kind == "rename":
        return {(op["to"] if k == c else k): v for k, v in cols.items()}
    if kind == "swap":
        return {**cols, c: cols[op["with"]], op["with"]: cols[c]}
    if kind == "drop":
        return {k: v for k, v in cols.items() if k != c}
    if kind == "repeats":
        return {k: tuple(v) for k, v in zip(cols, zip(*dict.fromkeys(zip(*cols.values()))))}
    p = contract["columns"][c]
    if kind == "scale some":
        want, new = expected(cols, contract, c), []
        for v, w in zip(cols[c], want):
            s = scale(v, op["how"], p["decimals"])
            new.append(s if v is not None and w is not None and not same_value(v, w) and near(s, w) else v)
        return {**cols, c: tuple(new)}
    return {**cols, c: fix_column(cols[c], op, p)}


def near(a, b):
    x, y = num(a), num(b)
    return x is not None and y is not None and abs(x - y) <= max(1, abs(y) * 0.005)


def describe(op):
    c = op.get("column")
    return {"rename": lambda: f"rename {c} to {op['to']}", "swap": lambda: f"swap {c} and {op['with']}",
            "drop": lambda: f"ignore the new column {c}", "repeats": lambda: "remove repeated rows",
            "blank": lambda: f"treat placeholder text in {c} as missing",
            "number": lambda: f"read {c} as a number" + (" (comma is the decimal point)" if op["comma"] == "decimal" else ""),
            "scale": lambda: f"{c}: {op['how']}", "scale some": lambda: f"{c}: {op['how']}, only in rows that disagree",
            "time": lambda: f"read {c} as {op['format']}", "known": lambda: f"match {c} to its known values",
            "text": lambda: f"{c}: {op['how']}"}[op["op"]]()


# ------------------------------------------------------------------ checking
class Antibody:
    def __init__(self, contract, drill=None):
        """drill: the result of vaccinate(). Repairs that failed the drill always need a person."""
        self.contract = contract
        self.barred = {(d["repair"], d["column"]) for d in drill or [] if d["outcome"] == "wrong"}
        self.columns = {}
        for c, p in contract["columns"].items():
            self.columns[c] = {**p, "values_set": set(p.get("values", ())), "shapes_set": set(p.get("shapes", ()))}
        self.approved = set()
        self._cache = {}

    # ---- one column on its own
    def column_problems(self, c, col):
        key = (c, col)
        if key not in self._cache:
            p, bad = self.columns[c], []
            m = measures(col, p)
            if any(v is not None and v.strip().casefold() in NULLS and v not in p["values_set"] for v in set(col)):
                bad.append(f"{c}: placeholder text")
            for k, (lo, hi) in p["limits"].items():
                v = m.get(k)
                if v is None:
                    bad.append(f"{c}: no usable values")
                    break
                if k in ("first", "last"):
                    v -= p["latest"]
                if k in ("readable", "known", "shaped"):
                    hi = 1
                if k == "missing":
                    lo = 0
                if not lo <= v <= hi:
                    bad.append(f"{c}: {k}")
            self._cache[key] = bad
        return self._cache[key]

    # ---- evidence that links columns together
    def links(self, cols):
        out = {}
        for r in self.contract["relations"]:
            if all(r[k] in cols for k in "abc"):
                rate = relation_rate(cols, r["form"], r["a"], r["b"], r["c"])
                name = r["form"].format(**r)
                out[name] = ({r["a"], r["b"], r["c"]}, None if rate is None else rate >= r["least"])
        for r in self.contract["lookups"]:
            if r["to"] in cols and all(k in cols for k in r["keys"]):
                rate, hit = lookup_rate(cols, r, r["table"])
                name = " + ".join(r["keys"]) + " decides " + r["to"]
                out[name] = ({r["to"], *r["keys"]}, None if rate is None else rate >= r["least"])
        return out

    def problems(self, cols):
        want = self.contract["columns"]
        bad = [f"missing column {c}" for c in want if c not in cols]
        bad += [f"unexpected column {c}" for c in cols if c not in want]
        links = self.links(cols)
        # A shift is real, not a fault, when a rule that depends on the unit still holds.
        # Sums and products do not qualify: they also hold if every part is wrong by the same factor.
        fixed = {c for r in self.contract["relations"] if r["form"].startswith("clock")
                 and links.get(r["form"].format(**r), (0, None))[1] for c in (r["a"], r["b"], r["c"])}
        fixed |= {r["to"] for r in self.contract["lookups"]
                  if links.get(" + ".join(r["keys"]) + " decides " + r["to"], (0, None))[1]}
        for c in want:
            if c in cols:
                found = self.column_problems(c, cols[c])
                bad += [b for b in found if c not in fixed or b.split(": ")[1] not in ("low", "middle", "high", "negative")]
        bad += [f"broken rule: {k}" for k, (_, ok) in links.items() if ok is False]
        n = len(next(iter(cols.values())))
        if 1 - len(set(zip(*cols.values()))) / n > self.contract["repeats"]:
            bad.append("repeated rows")
        key = self.contract["key"]
        if key and all(k in cols for k in key) and len(set(zip(*(cols[k] for k in key)))) < len(set(zip(*cols.values()))):
            bad.append("different rows share the same " + " + ".join(key))
        if not self.contract["rows"][0] <= n <= self.contract["rows"][1]:
            bad.append(f"unusual number of rows ({n})")
        return bad

    # ---- repair options for one column
    def options(self, c, col, linked, wide):
        """Every short chain of repairs that leaves this column looking healthy by itself."""
        p = self.columns[c]
        found = {} if self.column_problems(c, col) else {col: []}
        start = [(col, [])]
        blank = fix_column(col, {"op": "blank"}, p)
        if blank != col:
            start.append((blank, [{"op": "blank", "column": c}]))
        todo = list(start)
        if p["kind"] == "number":
            for v, ops in start:
                for comma in ("thousands", "decimal"):
                    op = {"op": "number", "column": c, "comma": comma}
                    todo.append((fix_column(v, op, p), ops + [op]))
            if wide or linked or not found:
                for v, ops in list(todo):
                    if all(x is None or NUMBER.match(x) for x in v):
                        for how in SCALES:
                            op = {"op": "scale", "column": c, "how": how}
                            todo.append((fix_column(v, op, p), ops + [op]))
        elif p["kind"] == "time":
            for v, ops in start:
                for f in FORMATS:
                    for whole in (False, True):
                        if f != p["format"]:
                            op = {"op": "time", "column": c, "format": f, "all": whole}
                            todo.append((fix_column(v, op, p), ops + [op]))
        elif p["kind"] in ("category", "text"):
            for v, ops in start:
                todo.append((fix_column(v, {"op": "known"}, p), ops + [{"op": "known", "column": c}]))
                for how in ("trim", "upper", "lower") + (("zeros",) if p["width"] else ()):
                    op = {"op": "text", "column": c, "how": how}
                    todo.append((fix_column(v, op, p), ops + [op]))
        for v, ops in todo:
            if v not in found and not self.column_problems(c, v):
                found[v] = ops
        if not found and p["kind"] == "number":   # a real shift may be confirmed later by a rule
            for v, ops in start + [t for t in todo if t[1] and t[1][-1]["op"] == "number"]:
                if all(b.split(": ")[1] in ("low", "middle", "high", "negative") for b in self.column_problems(c, v)):
                    found.setdefault(v, ops)
        return [(v, ops) for v, ops in found.items()]

    # ---- how the columns could be lined up
    def layouts(self, cols, problems):
        want = self.contract["columns"]
        extra, missing = [c for c in cols if c not in want], [c for c in want if c not in cols]
        if len(missing) > 4 or len(extra) > 6:
            return []
        out = []
        for pick in permutations(extra, len(missing)) if len(extra) >= len(missing) else []:
            ops = [{"op": "rename", "column": a, "to": b} for a, b in zip(pick, missing)]
            ops += [{"op": "drop", "column": c} for c in extra if c not in pick]
            out.append(ops)
        if not extra and not missing and problems:
            suspect = {c for c in want if any(b.startswith(c + ":") for b in problems)}
            for names, ok in self.links(cols).values():
                suspect |= names if ok is False else set()
            for a, b in combinations([c for c in want if c in suspect], 2):
                words = ("category", "text")
                if want[a]["kind"] == want[b]["kind"] or want[a]["kind"] in words and want[b]["kind"] in words:
                    out.append([{"op": "swap", "column": a, "with": b}])
        return out

    def run(self, cols, ops):
        for op in ops:
            cols = apply(cols, op, self.contract)
        return cols

    # ---- search
    def candidates(self, cols, first):
        winners, tested = [], 0
        early = [{"op": "repeats"}] if "repeated rows" in first else []   # removed first
        cols = self.run(cols, early)
        for layout in self.layouts(cols, first):
            state = self.run(cols, layout)
            if set(state) != set(self.contract["columns"]):
                continue
            broken = set()
            for names, ok in self.links(state).values():
                broken |= names if ok is False else set()
            choices = []
            for c in self.contract["columns"]:
                found = self.options(c, state[c], c in broken, False)
                if not found:
                    break
                found.sort(key=lambda f: len(f[1]))
                if c not in broken and not found[0][1]:
                    found = found[:1]
                choices.append((c, found))
            else:
                size = 1
                for _, f in choices:
                    size *= len(f)
                if size > 4000:   # too many combinations: change at most two columns away from the simplest
                    base = [f[0] for _, f in choices]
                    combos = [tuple(base)]
                    for i, j in combinations(range(len(choices)), 2):
                        for x, y in product(choices[i][1], choices[j][1]):
                            q = list(base)
                            q[i], q[j] = x, y
                            combos.append(tuple(q))
                else:
                    combos = product(*(f for _, f in choices))
                done = set()
                for combo in combos:
                    new = {c: v for (c, _), (v, _) in zip(choices, combo)}
                    ops = layout + [o for _, chain in combo for o in chain]
                    mark = tuple(json.dumps(o, sort_keys=True) for o in ops)
                    if mark in done:
                        continue
                    done.add(mark)
                    tested += 1
                    ops = early + ops
                    if ops and not self.problems(new) and not self.mixed(state, ops):
                        winners.append((ops, new))
            # a fault that hits only some rows, seen through a lookup rule
            for r in self.contract["lookups"]:
                if r["to"] in broken and self.columns[r["to"]]["kind"] == "number":
                    for how in SCALES:
                        ops = layout + [{"op": "scale some", "column": r["to"], "how": how}]
                        new, ops = self.run(cols, ops), early + ops
                        tested += 1
                        whole = [{"op": "scale", "column": r["to"], "how": how}]
                        if self.mixed(state, whole) and new[r["to"]] != state[r["to"]] and not self.problems(new):
                            winners.append((ops, new))
        # keep only repairs with nothing unnecessary in them
        marks = [{json.dumps(o, sort_keys=True) for o in ops} for ops, _ in winners]
        winners = [w for w, m in zip(winners, marks) if not any(n < m for n in marks)]
        distinct = {}
        for ops, new in winners:
            distinct.setdefault(digest(new), (ops, new))
        return list(distinct.values()), tested

    def mixed(self, cols, ops):
        """True if some rows already agree with the evidence, so scaling every row would break them."""
        for op in ops:
            if op["op"] == "scale" and any(r["to"] == op["column"] for r in self.contract["lookups"]):
                c, p = op["column"], self.columns[op["column"]]
                for v, w in zip(cols[c], expected(cols, self.contract, c)):
                    if v is not None and w is not None and same_value(v, w) and not same_value(
                            scale(v, op["how"], p["decimals"]), w):
                        return True
        return False

    # ---- does anything separate back the repair up?
    def doubts(self, cols, ops, new):
        """Reasons a person should confirm. Empty means the repair has independent support."""
        out, good = [], {k: names for k, (names, ok) in self.links(new).items() if ok}
        for i, op in enumerate(ops):
            kind, c = op["op"], op.get("to") if op["op"] == "rename" else op.get("column")
            if kind == "drop":
                out.append(f"a new column appeared: {c}")
            if (kind, c) in self.barred:
                out.append(f"failed its own drill: {describe(op)}")
            if kind not in ("rename", "swap", "scale", "scale some"):
                continue
            involved = {c, op.get("with")} - {None}
            if kind == "rename":
                backed = any(c in names for names in good.values()) or self.recognised(c, new[c])
            else:
                # The rule must have been broken before any rescaling, otherwise it proves nothing.
                before = self.links(self.run(cols, [o for j, o in enumerate(ops) if j != i and o["op"] not in ("scale", "scale some")]))
                backed = kind == "swap" and all(self.recognised(x, new[x]) for x in involved) or any(names & involved and before.get(k, (0, None))[1] is False for k, names in good.items())
            if not backed:
                out.append(f"nothing else in the data confirms: {describe(op)}")
            if kind == "scale some":
                unknown = sum(v is not None and (w is None or not near(v, w))
                              for v, w in zip(new[c], expected(new, self.contract, c)))
                if unknown:
                    out.append(f"{unknown} rows of {c} cannot be checked")
        return out

    def recognised(self, c, col):
        """True if the values belong to column c and to no other column."""
        def share(name):
            known = self.columns[name]["values_set"]
            full = [v for v in col if v is not None]
            return sum(v in known for v in full) / len(full) if full else 0
        others = [share(o) for o in self.columns if o != c and self.columns[o]["values_set"]]
        return self.columns[c]["kind"] != "number" and share(c) > 0.8 and max(others, default=0) < 0.5

    # ---- the decision
    def heal(self, rows):
        if not rows:
            return self._result("stopped", rows, None, [], ["empty batch"], 0)
        self._cache.clear()
        cols = to_columns(rows)
        first = self.problems(cols)
        if not first:
            return self._result("healthy", rows, cols, [], [], 0)
        winners, tested = self.candidates(cols, first)
        if len(winners) > 1:
            shown = " OR ".join(" + ".join(map(describe, ops)) for ops, _ in winners[:3])
            return self._result("stopped", rows, None, [], [f"{len(winners)} repairs fit: {shown}"], tested)
        if not winners:
            return self._result("stopped", rows, None, [], ["no repair fits"] + first, tested)
        ops, new = winners[0]
        doubts = self.doubts(cols, ops, new)
        if doubts and digest(ops) not in self.approved:
            return self._result("approval", rows, new, ops, doubts, tested)
        return self._result("repaired", rows, new, ops, first, tested)

    def approve(self, result):
        """A person confirms a proposed repair. The same repair is then trusted next time."""
        if result["status"] != "approval":
            raise ValueError("only results waiting for approval can be approved")
        self.approved.add(digest(result["repairs"]))
        return {**result, "status": "repaired"}

    def _result(self, status, rows, new, ops, reasons, tested):
        out = None if new is None else to_rows(new)
        cert = None if new is None else {
            "input": digest(to_rows(to_columns(rows))), "output": digest(out),
            "contract": digest(self.contract), "repairs": ops}
        return {"status": status, "rows": out, "repairs": ops, "reasons": reasons,
                "tested": tested, "certificate": cert}


def verify(rows, certificate, contract):
    cols = to_columns(rows)
    if digest(to_rows(cols)) != certificate["input"] or digest(contract) != certificate["contract"]:
        return False
    for op in certificate["repairs"]:
        cols = apply(cols, op, contract)
    return digest(to_rows(cols)) == certificate["output"]


# ------------------------------------------------------------------ vaccination
def practice_faults(cols, contract):
    """Yield (fault, column, repair kind, broken batch): plausible faults for every column."""
    def each(col, f):
        return tuple(None if v is None else f(v) for v in col)
    columns = contract["columns"]
    for c, p in columns.items():
        yield "renamed", c, "rename", {(f"{c}_v2" if k == c else k): v for k, v in cols.items()}
        yield "blanks sent as N/A", c, "blank", {**cols, c: tuple("N/A" if v is None else v for v in cols[c])}
        if p["kind"] == "number":
            for how in ("multiply by 100", "divide by 1000", "miles to km", "km to miles", "minutes to seconds",
                        "minutes to hours", "flip the sign"):
                table = {"minutes to hours": (1 / 60, 0)}.get(how) or SCALES[how]
                yield how, c, "scale", {**cols, c: each(cols[c], lambda v: f"{float(v) * table[0]:.6f}".rstrip("0").rstrip(".") if NUMBER.match(v) else v)}
            yield "quietly 3% lower", c, "none", {**cols, c: each(cols[c], lambda v: f"{float(v) * 0.97:.{p['decimals']}f}" if NUMBER.match(v) else v)}
            yield "sent as text with commas and a unit", c, "number", {**cols, c: each(cols[c], lambda v: f"{float(v):,} u" if NUMBER.match(v) else v)}
        elif p["kind"] == "time":
            for f in ("%d/%m/%Y", "%m/%d/%Y", "epoch s"):
                def again(v, f=f):
                    t = read_time(v, p["format"])
                    return v if t is None else write_time(t, f)
                yield "sent as " + f, c, "time", {**cols, c: each(cols[c], again)}
        elif p["kind"] in ("category", "text"):
            yield "lower case with spaces", c, "known", {**cols, c: each(cols[c], lambda v: f" {v.lower()} ")}
    names = list(columns)
    for a, b in combinations(names, 2):
        if columns[a]["kind"] == columns[b]["kind"]:
            yield f"swapped with {b}", a, "swap", {**cols, a: cols[b], b: cols[a]}


def vaccinate(contract, batch):
    """Break a healthy batch in many ways and record what heal() does with each one.

    Use a healthy batch that is newer than the ones the contract learned from.
    Outcomes: repaired, asked, stopped, missed (the fault was not noticed), wrong (a bad repair was trusted).
    """
    body, cols, record = Antibody(contract), to_columns(batch), []
    for fault, c, kind, broken in practice_faults(cols, contract):
        if broken == cols:
            continue
        r = body.heal(to_rows(broken))
        if r["status"] == "healthy":
            outcome = "missed"
        elif r["status"] in ("approval", "stopped"):
            outcome = {"approval": "asked"}.get(r["status"], "stopped")
        else:
            got = to_columns(r["rows"])
            fine = set(got) == set(cols) and all(
                x == y or (x and y and same_value(x, y)) for k in cols for x, y in zip(got[k], cols[k])) \
                and len(got[c]) == len(cols[c])
            outcome = "repaired" if fine else "wrong"
        record.append({"fault": fault, "column": c, "repair": kind, "outcome": outcome})
    return record
