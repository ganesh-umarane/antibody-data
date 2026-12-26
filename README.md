# Antibody

[![tests](https://github.com/ganesh-umarane/antibody-data/actions/workflows/tests.yml/badge.svg)](https://github.com/ganesh-umarane/antibody-data/actions/workflows/tests.yml)

**Repairs broken data files automatically, but only when the data itself proves the repair is right. Otherwise it asks a person or stops.**

Pure Python. Nothing to install. No AI model, and your data never leaves your computer.

## The problem

Every morning a file arrives from a supplier, a shop or another team, and a dashboard reads it. One day the file changes without warning:

- the column `amount` is now called `total_amt`
- prices arrive in cents instead of dollars, or distances in km instead of miles
- dates change from `2026-12-26` to `26/12/2026`

The dashboard breaks or, worse, shows wrong numbers that nobody notices. Checks can stop the file, but someone still has to work out what happened. Antibody does that part.

## Try it in two minutes

You need Python 3.10 or newer. The example uses real flight data.

```
git clone https://github.com/ganesh-umarane/antibody-data
cd antibody-data
python example.py
python cli.py learn example/history
python cli.py heal example/broken.csv
```

On Windows, use `py` if `python` is not found. Learning takes about a minute.

`broken.csv` has a renamed column, miles turned into text in km, and repeated rows:

```
REPAIRED
  repair: remove repeated rows
  repair: rename dist to distance
  repair: read distance as a number
  repair: distance: km to miles
```

Now try one that it should not repair by itself, and one that it should refuse:

```
python cli.py heal example/unsure.csv       # APPROVAL: nothing else in the data confirms the repair
python cli.py heal example/lookalike.csv    # STOPPED: a similar column took the place of the real one
```

## Use it on your own files

Put at least 6 healthy CSV files with the same columns in a folder, named so that they sort from oldest to newest. More history is better: the tests used 28 files.

```
python cli.py learn my_history_folder
python cli.py heal new.csv                         # check a new file, repair it if that is safe
python cli.py approve new.csv                      # accept a repair that was waiting for you
python cli.py verify new.csv new.repaired.csv      # prove how the output was made
```

Your original file is never changed. Repairs go to `new.repaired.csv`.

`learn` writes `contract.json`. **It contains values from your data, so do not publish it.**

Or from Python:

```python
from antibody import Antibody, learn, vaccinate

contract = learn(history[:-1])                    # a list of batches, each a list of dicts
drill = vaccinate(contract, history[-1])          # break healthy data on purpose, see what happens
result = Antibody(contract, drill).heal(new_rows)

if result["status"] in ("healthy", "repaired"):
    load(result["rows"])
else:
    alert(result["reasons"], result["repairs"])
```

| Status | Meaning | Load it? |
|---|---|---|
| `healthy` | Nothing wrong was found | Yes |
| `repaired` | One repair fits, and separate evidence supports it or a person approved it | Yes |
| `approval` | One repair fits, but only a person can confirm it | Not yet |
| `stopped` | No repair fits, or several do | No |

## What it can repair

Renamed columns, swapped columns, changed units (money, distance, weight, time, temperature), numbers sent as text, changed date formats, messy case and spaces, lost leading zeros, repeated rows, blanks sent as `N/A`, and several of these at once.

## How it works

```mermaid
flowchart LR
  A[Healthy past files] --> B[Learn rules]
  B --> C[Self-drill:<br/>break healthy data]
  C --> D{New file}
  D -->|passes| E[healthy]
  D -->|fails| F[Try every repair<br/>on copies]
  F -->|none or several fit| G[stopped]
  F -->|one fits| H{Separate<br/>evidence?}
  H -->|yes| I[repaired<br/>+ certificate]
  H -->|no| J[approval]
```

1. **It learns rules from past files.** From real flight data it found, without being told, that `origin + dest` decides `distance` and that scheduled time + delay = actual time.
2. **It looks for every repair that fits**, not just the first. If two fit, it stops.
3. **It asks for independent evidence.** "The numbers look normal again" is not enough. A unit change is applied automatically only if a rule was broken before the repair and holds after it. If price and total are both 100 times too big, `quantity × price = total` still holds, so that rule proves nothing and a person is asked.
4. **It vaccinates itself.** After learning, it breaks its own healthy data in many ways and records what it repairs, asks about, stops or misses. A repair that goes wrong in this drill can never run without a person. Faults it misses are listed as blind spots.
5. **Every repair can be replayed.** A certificate stores fingerprints of the input, output and rules. It detects changes, but it is not a digital signature.

## Results

Full tables are in `report.html` (download it and open it in a browser). The plan, [PLAN.md](PLAN.md), was written before the engine, and [STEPS.md](STEPS.md) tells the whole story, including what went wrong.

| Test | Result |
|---|---|
| Frozen version, 39 held-out days | 536 of 585 fixable batches repaired (91.6%). 4 of 858 broken batches loaded wrong data (0.5%). |
| Final version, 19 other days | 245 of 285 repaired (86.0%). 0 of 418 loaded wrong data. |
| All 153 untouched days, Aug-Dec | 150 passed |
| PipeMend faults, after bug fixes | 40 of 100 repaired, 27 correctly proposed, 5 of 125 loaded wrong data |
| Raha, five real dirty tables | 0 of 40 batches repaired, all stopped. 12 of 40 clean batches were false alarms. |

The flight faults were injected by this project, so those results show how it handles these kinds of fault, not every fault.
The first prototype learned from 10 days instead of 28, which may put it at some disadvantage in the comparison.

## Limits

- A small change that stays within normal daily variation goes unnoticed if nothing else checks that column. In PipeMend, amounts silently reported after fees were loaded every time.
- It repairs changes to a whole feed. It does not correct scattered typing errors.
- It cannot know exchange rates, time zones or the meaning of a renamed code.
- It needs a steady history. New routes, products or seasons can cause false alarms until it learns again.
- It works in memory. Batches of about 1,000 rows take up to a few seconds. Larger files have not been tested.
- It is a prototype and has not run in a live company pipeline.

## Related work

Self-healing data pipelines are an active field, and this project does not claim to have invented them.

- Auto-Validate-by-History (Microsoft, KDD 2023) learns checks from past runs. It detects problems.
- DriftMender, self-healing-cdc and Mend use a language model to propose repairs, then check them.
- Chaos engineering for data injects faults to test monitoring.

What is different here is the combination: rules learned from history, a strict test for independent evidence, and a self-drill that decides which repairs may run alone. A short search found no project with the same combination. That is not proof that none exists.

## Files

| File | What it is |
|---|---|
| `antibody.py` | The engine. The only file you need in your own project. |
| `cli.py` | The command-line tool |
| `example.py` | Makes the example files |
| `faults.py`, `evaluate.py`, `outside.py`, `report.py` | The tests on real data. `outside.py` also needs `pandas` and `duckdb`. |
| `results_*.json` | Raw results behind every number above |

## Help improve it

Found a file it handled badly? Please [open an issue](https://github.com/ganesh-umarane/antibody-data/issues) that says what changed in the file and what Antibody did. Do not post private data. A few made-up rows are enough.

If it saved you some time, a star helps other people find it.

## Credits

- Built by [Ganesh Umarane](https://github.com/ganesh-umarane) with Claude, an AI assistant, which wrote the code and ran the tests.

- All code here was written for this project. No code from other projects is included.
- `data/flights.csv.gz` is derived from the `nycflights13` package (CC0), which is based on US Bureau of Transportation Statistics records.
- [PipeMend](https://github.com/akshaysharma1088/pipemend) (Akshay Sharma, MIT) and [Raha](https://github.com/BigDaMa/raha) (Apache 2.0) were used only for testing and are not included.

## Licence

[MIT](LICENSE). Free to use, change and share, including at work.
