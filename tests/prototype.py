"""Antibody: an immune system for data pipelines. Standard library only.

learn()  -> builds a contract from healthy batches (no hand-written rules)
heal()   -> breaks down a bad batch, tries repairs on isolated copies,
            and promotes one only if it is the single repair that fits.
            Status "proposed" means a person must approve before loading.
verify() -> replays a certificate to prove what was changed
"""
import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from itertools import permutations

PASS = 0.85          # every check must reach this
MAX_STEPS = 5        # longest chain of repairs to consider
BEAM = 10            # parallel copies kept at each step
SCALES = {
    "divide by 100 (minor to major currency unit)": 0.01,
    "multiply by 100": 100,
    "divide by 1000": 0.001,
    "multiply by 1000": 1000,
    "miles to km": 1.609344,
    "km to miles": 0.621371,
    "lb to kg": 0.453592,
    "kg to lb": 2.204623,
}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def digest(obj):
    raw = json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def shape(v):
    s = re.sub(r"[A-Za-z]", "A", str(v))
    return re.sub(r"\d", "9", s)


def quantiles(values):
    s = sorted(values)
    return [s[int(q * (len(s) - 1))] for q in (0.1, 0.5, 0.9)]


def columns(rows):
    return sorted({k for r in rows for k in r})


def parse_iso(v):
    try:
        return date.fromisoformat(v) if ISO.match(str(v)) else None
    except ValueError:
        return None


# ---------------------------------------------------------------- learning
def profile(values):
    full = [v for v in values if v is not None]
    if not full:
        raise ValueError("cannot learn from an empty column")
    p = {"nulls": 1 - len(full) / len(values)}
    distinct = len(set(full))
    if all(is_num(v) for v in full):
        p.update(kind="number", q=quantiles(full),
                 whole=all(float(v).is_integer() for v in full))
    elif all(parse_iso(v) for v in full):
        p.update(kind="date", last=max(full))
    elif distinct <= 30 and distinct / len(full) < 0.2:
        p.update(kind="category", values=sorted(set(full)))
    else:
        p.update(kind="text", shapes=sorted(set(map(shape, full)))[:50],
                 unique=distinct == len(full))
    return p


def product_holds(rows, a, b, c):
    ok = 0
    for r in rows:
        x, y, z = r.get(a), r.get(b), r.get(c)
        if is_num(x) and is_num(y) and is_num(z):
            ok += abs(x * y - z) <= max(0.02, abs(z) * 0.01)
    return ok / len(rows)


def learn(rows):
    """Infer column profiles and a * b = c relations from healthy rows."""
    if not rows:
        raise ValueError("learn() needs at least one row")
    cols = {c: profile([r.get(c) for r in rows]) for c in columns(rows)}
    nums = [c for c, p in cols.items() if p["kind"] == "number"]
    rel = [[a, b, c] for a, b, c in permutations(nums, 3)
           if a < b and product_holds(rows, a, b, c) > 0.99]
    return {"columns": cols, "relations": rel}


# ---------------------------------------------------------------- checking
def fit(values, p):
    """How well does a column match what was learned? 0 to 1."""
    n = len(values)
    full = [v for v in values if v is not None]
    if not full:
        return 0.0
    completeness = min(1.0, 1 - (1 - len(full) / n) + p["nulls"] + 0.02)
    if p["kind"] == "number":
        good = [v for v in full if is_num(v)]
        if not good:
            return 0.0
        spread = (p["q"][2] - p["q"][0]) or abs(p["q"][1]) or 1
        gap = sum(abs(a - b) for a, b in zip(quantiles(good), p["q"])) / 3
        s = max(0.0, 1 - gap / spread) * len(good) / len(full)
        if p["whole"]:
            s *= sum(float(v).is_integer() for v in good) / len(good)
    elif p["kind"] == "date":
        last = date.fromisoformat(p["last"])
        lo, hi = last - timedelta(days=10), last + timedelta(days=60)
        s = sum(bool(d and lo <= d <= hi) for d in map(parse_iso, full)) / len(full)
    elif p["kind"] == "category":
        known = set(p["values"])
        s = sum(v in known for v in full) / len(full)
    else:
        known = set(p["shapes"])
        s = sum(shape(v) in known for v in full) / len(full)
        if p["unique"]:
            s *= len(set(full)) / len(full)
    return s * completeness


def check(rows, contract):
    have, want = set(columns(rows)), set(contract["columns"])
    out = {}
    for c, p in contract["columns"].items():
        out[f"column:{c}"] = fit([r.get(c) for r in rows], p) if c in have else 0.0
    for a, b, c in contract["relations"]:
        out[f"relation:{a} * {b} = {c}"] = (
            product_holds(rows, a, b, c) if {a, b, c} <= have else 0.0)
    out["no extra columns"] = 0.0 if have - want else 1.0
    keys = [json.dumps(r, sort_keys=True, default=str) for r in rows]
    out["no repeated rows"] = 1.0 if len(set(keys)) == len(keys) else 0.0
    return {k: round(v, 4) for k, v in out.items()}


def healthy(checks):
    return min(checks.values()) >= PASS


# ---------------------------------------------------------------- repairs
def to_number(v):
    if is_num(v) or v is None:
        return v
    s = re.sub(r"[^\d.\-]", "", str(v))
    try:
        return float(s)
    except ValueError:
        return v


def to_date(v, fmt):
    try:
        if fmt == "epoch":
            return datetime.fromtimestamp(v, timezone.utc).date().isoformat()
        return datetime.strptime(str(v), fmt).date().isoformat()
    except (ValueError, TypeError, OverflowError, OSError):
        return v


def apply(rows, op, contract):
    """Return repaired copies. The original rows are never modified."""
    kind, c = op["op"], op.get("column")
    if kind == "dedupe":
        seen, out = set(), []
        for r in rows:
            k = json.dumps(r, sort_keys=True, default=str)
            if k not in seen:
                seen.add(k)
                out.append(dict(r))
        return out
    if kind == "rename":
        return [{(op["to"] if k == c else k): v for k, v in r.items()} for r in rows]
    if kind == "parse_number":
        f = to_number
    elif kind == "scale":
        def f(v):
            return round(v * op["factor"], 6) if is_num(v) else v
    elif kind == "parse_date":
        def f(v):
            return to_date(v, op["format"])
    elif kind == "normalise":
        lookup = {str(v).strip().casefold(): v for v in contract["columns"][c]["values"]}

        def f(v):
            return lookup.get(str(v).strip().casefold(), v)
    else:
        raise ValueError(f"unknown repair: {kind}")
    return [{**r, c: f(r[c])} if c in r else dict(r) for r in rows]


def describe(op):
    c = op.get("column")
    return {
        "dedupe": lambda: "remove repeated rows",
        "rename": lambda: f"rename {c} to {op['to']}",
        "parse_number": lambda: f"read {c} as a number",
        "scale": lambda: f"{c}: {op['why']}",
        "parse_date": lambda: f"read {c} as {op['format']}",
        "normalise": lambda: f"clean up spelling and case in {c}",
    }[op["op"]]()


def plausible_in_real_life(ops):
    """A shift under 10x could be a real change in the world, not a unit error."""
    return any(o["op"] == "scale" and 0.1 < o["factor"] < 10 for o in ops)


def proposals(rows, checks, contract, done=()):
    have, want = set(columns(rows)), contract["columns"]
    ops = []
    if checks["no repeated rows"] < 1:
        ops.append({"op": "dedupe"})
    for extra in sorted(have - set(want)):
        for missing in sorted(set(want) - have):
            ops.append({"op": "rename", "column": extra, "to": missing})
    for c, p in want.items():
        if c not in have or checks[f"column:{c}"] >= PASS:
            continue
        values = [r.get(c) for r in rows if r.get(c) is not None]
        if p["kind"] == "number":
            if any(not is_num(v) for v in values):
                ops.append({"op": "parse_number", "column": c})
            elif not any(o["op"] == "scale" and o["column"] == c for o in done):
                ops += [{"op": "scale", "column": c, "factor": f, "why": w}
                        for w, f in SCALES.items()]
        elif p["kind"] == "date":
            ops += [{"op": "parse_date", "column": c, "format": f}
                    for f in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "epoch")]
        elif p["kind"] == "category":
            ops.append({"op": "normalise", "column": c})
    return ops


# ---------------------------------------------------------------- healing
class Antibody:
    def __init__(self, contract):
        self.contract = contract
        self.memory = {}

    def _signature(self, rows, checks):
        return digest([columns(rows), sorted(k for k, v in checks.items() if v < PASS)])

    def _certificate(self, before, after, ops, checks):
        return {"input": digest(before), "output": digest(after),
                "contract": digest(self.contract), "repairs": ops, "checks": checks}

    def _result(self, status, before, after, ops, checks, **extra):
        cert = self._certificate(before, after, ops, checks) if after is not None else None
        return {"status": status, "rows": after, "repairs": ops, "checks": checks,
                "certificate": cert, "tested": 0, "reason": "", **extra}

    def heal(self, rows):
        if not rows:
            return self._result("quarantined", rows, None, [], {}, reason="empty batch")
        first = check(rows, self.contract)
        if healthy(first):
            return self._result("healthy", rows, rows, [], first)

        sig = self._signature(rows, first)
        if sig in self.memory:
            fixed = rows
            for op in self.memory[sig]:
                fixed = apply(fixed, op, self.contract)
            checks = check(fixed, self.contract)
            if healthy(checks):
                return self._result("remembered", rows, fixed, self.memory[sig],
                                    checks, tested=1)

        beam, seen, winners, tested = [(rows, [], first)], {digest(rows)}, [], 0
        for _ in range(MAX_STEPS):
            nxt = []
            for state, ops, checks in beam:
                for op in proposals(state, checks, self.contract, ops):
                    copy = apply(state, op, self.contract)
                    h = digest(copy)
                    if h in seen:
                        continue
                    seen.add(h)
                    tested += 1
                    result = check(copy, self.contract)
                    (winners if healthy(result) else nxt).append((copy, ops + [op], result))
            nxt.sort(key=lambda s: -sum(s[2].values()))
            beam = nxt[:BEAM]
            if not beam:
                break

        if len(winners) == 1:
            fixed, ops, checks = winners[0]
            if plausible_in_real_life(ops):
                return self._result("proposed", rows, fixed, ops, checks, tested=tested,
                                    reason="this fix fits, but a real change could look the same")
            self.memory[sig] = ops
            return self._result("repaired", rows, fixed, ops, checks, tested=tested)
        if winners:
            options = [" + ".join(map(describe, w[1])) for w in winners[:4]]
            return self._result("quarantined", rows, None, [], first, tested=tested,
                                reason="more than one repair fits: " + " OR ".join(options))
        failed = [k for k, v in first.items() if v < PASS]
        return self._result("quarantined", rows, None, [], first, tested=tested,
                            reason="no repair fits; failed: " + ", ".join(failed))


def verify(rows, certificate, contract):
    """Replay the repairs and confirm every fingerprint in the certificate."""
    if digest(rows) != certificate["input"] or digest(contract) != certificate["contract"]:
        return False
    for op in certificate["repairs"]:
        rows = apply(rows, op, contract)
    return digest(rows) == certificate["output"] and check(rows, contract) == certificate["checks"]


def summary(results):
    return dict(Counter(r["status"] for r in results))
