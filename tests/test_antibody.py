import copy
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from antibody import Antibody, clean_number, digest, learn, vaccinate, verify  # noqa: E402
from faults import change, dmy, rename, repeat, swap  # noqa: E402


def shop(rng, day, n=200):
    """A small made-up shop feed: quantity x price = total, sku decides price."""
    prices = {f"SKU-{i}": 20 + i * 7 for i in range(30)}
    out = []
    for i in range(n):
        sku, q = rng.choice(list(prices)), rng.randint(1, 9)
        out.append({"order": f"{day:03d}-{i:05d}", "day": f"2026-03-{day:02d}", "sku": sku,
                    "quantity": str(q), "price": str(prices[sku]), "total": str(q * prices[sku]),
                    "weight": f"{rng.uniform(1, 5):.2f}"})
    return out


class TestAntibody(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = random.Random(3)
        cls.batches = [shop(rng, d) for d in range(1, 13)]
        cls.contract = learn(cls.batches[:11])
        cls.clean = cls.batches[11]

    def heal(self, rows):
        return Antibody(self.contract).heal(rows)

    def test_learns_rules_and_key(self):
        forms = [r["form"].format(**r) for r in self.contract["relations"]]
        self.assertIn("price × quantity = total", forms)
        self.assertIn((["sku"], "price"), [(r["keys"], r["to"]) for r in self.contract["lookups"]])
        self.assertEqual(self.contract["key"], ["order"])

    def test_healthy(self):
        self.assertEqual(self.heal(self.clean)["status"], "healthy")

    def test_simple_repairs_are_exact(self):
        for name, bad in {
            "rename": rename(self.clean, sku="product"),
            "date": change(self.clean, "day", dmy),
            "text": change(self.clean, "total", lambda v: f"Rs. {int(v):,}.00"),
            "swap": swap(self.clean, "price", "quantity"),
            "repeats": repeat(self.clean, random.Random(1)),
        }.items():
            with self.subTest(name):
                r = self.heal(bad)
                self.assertEqual(r["status"], "repaired", r["reasons"])
                self.assertEqual({digest({k: float(v) if k == "total" else v for k, v in x.items()}) for x in r["rows"]},
                                 {digest({k: float(v) if k == "total" else v for k, v in x.items()}) for x in self.clean})

    def test_unconfirmed_repair_needs_a_person_once(self):
        bad = change(self.clean, "weight", lambda v: f"{float(v) * 2.2046226:.6f}")
        body = Antibody(self.contract)
        r = body.heal(bad)
        self.assertEqual(r["status"], "approval", r["reasons"])
        self.assertEqual(body.approve(r)["status"], "repaired")
        self.assertEqual(body.heal(bad)["status"], "repaired")

    def test_rule_that_never_broke_is_not_evidence(self):
        contract = {**self.contract, "lookups": []}   # nothing fixes the price any more
        bad = self.clean
        for c in ("price", "total"):
            bad = change(bad, c, lambda v: str(int(v) * 100))
        self.assertEqual(Antibody(contract).heal(bad)["status"], "approval")

    def test_unrepairable_is_stopped(self):
        self.assertEqual(self.heal([])["status"], "stopped")
        self.assertEqual(self.heal(self.clean[:50])["status"], "stopped")
        self.assertEqual(self.heal(self.batches[10])["status"], "stopped")

    def test_certificate(self):
        bad = change(self.clean, "day", dmy)
        before = copy.deepcopy(bad)
        cert = self.heal(bad)["certificate"]
        self.assertEqual(bad, before)
        self.assertTrue(verify(bad, cert, self.contract))
        bad[0]["quantity"] = "7777"
        self.assertFalse(verify(bad, cert, self.contract))

    def test_drill_bars_repairs_that_went_wrong(self):
        drill = [{"repair": "time", "column": "day", "outcome": "wrong", "fault": "x"}]
        r = Antibody(self.contract, drill).heal(change(self.clean, "day", dmy))
        self.assertEqual(r["status"], "approval")

    def test_reading_numbers(self):
        for text, comma, want in [("$1,234.50", "thousands", "1234.50"), ("$1,234.50", "decimal", "$1,234.50"),
                                  ("1.234,50 EUR", "decimal", "1234.50"), ("M-0123", "thousands", "123"),
                                  ("(45.10)", "thousands", "-45.10"), ("-7 km", "thousands", "-7")]:
            self.assertEqual(clean_number(text, comma), want)

    def test_impossible_dates_do_not_crash(self):
        bad = change(self.clean, "day", lambda v: "1768550400000")
        self.assertIn(self.heal(bad)["status"], ("stopped", "approval"))

    def test_drill_finds_blind_spots(self):
        missed = {(d["column"], d["fault"]) for d in vaccinate(self.contract, self.clean) if d["outcome"] == "missed"}
        self.assertIn(("weight", "quietly 3% lower"), missed)       # nothing else in the feed checks weight
        self.assertNotIn(("total", "quietly 3% lower"), missed)     # quantity x price = total catches this

    def test_drill_runs(self):
        out = vaccinate(self.contract, self.clean)
        self.assertGreater(len(out), 30)
        self.assertFalse([d for d in out if d["outcome"] == "wrong"])


if __name__ == "__main__":
    unittest.main()
