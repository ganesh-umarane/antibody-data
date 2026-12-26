"""Use Antibody on CSV files.

python cli.py learn  history_folder             learn from healthy CSV files (sorted by name, oldest first)
python cli.py heal   new.csv                    check one new file and repair it if that is safe
python cli.py approve new.csv                   accept a repair that was waiting for you, and trust it from now on
python cli.py verify new.csv new.repaired.csv   prove which repair produced the output
Learning writes contract.json. The newest healthy file is held back and used for the self-drill.
"""
import csv
import json
import sys
from pathlib import Path

from antibody import Antibody, describe, digest, learn, to_columns, to_rows, vaccinate, verify

STORE = Path("contract.json")


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{k: v or None for k, v in r.items()} for r in csv.DictReader(f)]


def write(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main(args):
    if len(args) < 2 or args[0] not in ("learn", "heal", "approve", "verify"):
        print(__doc__)
        return 2
    if args[0] == "learn":
        files = sorted(Path(args[1]).glob("*.csv"))
        if len(files) < 6:
            print("Please provide at least 6 healthy CSV files.")
            return 2
        batches = [read(f) for f in files]
        try:
            drill = vaccinate(learn(batches[:-1]), batches[-1])
            contract = learn(batches)
        except ValueError as e:
            print(f"Cannot learn from these files: {e}")
            return 2
        STORE.write_text(json.dumps({"contract": contract, "drill": drill, "approved": []}), encoding="utf-8")
        print("Rules it discovered:")
        for r in contract["relations"]:
            print("  " + r["form"].format(**r))
        for r in contract["lookups"]:
            print("  " + " + ".join(r["keys"]) + " decides " + r["to"])
        print("Self-drill on " + files[-1].name + ":")
        for o in ("repaired", "asked", "stopped", "missed", "wrong"):
            print(f"  {o:9}{sum(d['outcome'] == o for d in drill)}")
        blind = sorted({f"{d['column']} ({d['fault']})" for d in drill if d["outcome"] == "missed"})
        if blind:
            print("Blind spots, faults it would not notice:\n  " + "\n  ".join(blind))
        return 0
    if not STORE.exists():
        print("Run learn first.")
        return 2
    saved = json.loads(STORE.read_text(encoding="utf-8"))
    path = Path(args[1])
    rows, cert_file = read(path), path.with_suffix(".certificate.json")
    if args[0] == "verify":
        cert = json.loads(cert_file.read_text(encoding="utf-8"))
        ok = verify(rows, cert, saved["contract"]) and digest(to_rows(to_columns(read(args[2])))) == cert["output"]
        print("Verified." if ok else "NOT verified: a file or the contract has changed.")
        return 0 if ok else 1
    body = Antibody(saved["contract"], saved["drill"])
    body.approved = set(saved["approved"])
    r = body.heal(rows)
    if args[0] == "approve" and r["status"] == "approval":
        r = body.approve(r)
        STORE.write_text(json.dumps({**saved, "approved": sorted(body.approved)}), encoding="utf-8")
    print(r["status"].upper())
    for x in r["repairs"]:
        print("  repair: " + describe(x))
    for x in r["reasons"]:
        print("  reason: " + x)
    if r["status"] == "repaired":
        write(path.with_suffix(".repaired.csv"), r["rows"])
        cert_file.write_text(json.dumps(r["certificate"], indent=1), encoding="utf-8")
        print(f"  wrote {path.with_suffix('.repaired.csv').name} and {cert_file.name}")
    elif r["status"] == "approval":
        print("  Nothing was written. Run approve if the repair is right.")
    return 0 if r["status"] in ("healthy", "repaired") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
