# Antibody 2

Repairs a broken data feed, but only when separate evidence in the data supports the repair. Otherwise it asks a person or stops.

A daily file arrives with a renamed column, kilometres instead of miles, or a new date format. Checks can stop it, but someone still has to work out what happened. Antibody works out possible repairs, tests them on copies, and decides which are safe.

## Try it

Needs Python 3.10 or newer. Nothing to install.

```
python cli.py learn my_history_folder     # at least 6 healthy CSV files, oldest first by name
python cli.py heal new.csv                # check a new file, repair it if that is safe
python cli.py approve new.csv             # accept a repair that was waiting for you
python cli.py verify new.csv new.repaired.csv
python tests/test_antibody.py
```

| Status | Meaning | Load it? |
|---|---|---|
| `healthy` | Nothing wrong was found | Yes |
| `repaired` | One repair fits, and separate evidence supports it or a person approved it | Yes |
| `approval` | One repair fits, but only a person can confirm it | Not yet |
| `stopped` | No repair fits, or several do | No |

## How it works

1. **It learns rules from past files.** From real flight data it found, without being told, that `origin + dest` decides `distance` and that scheduled time + delay = actual time.
2. **It looks for every repair that fits**, not just the first. If two fit, it stops.
3. **It asks for independent evidence.** "The numbers look normal again" is not enough. A unit change is applied automatically only if a rule was broken before the repair and holds after it. If price and total are both 100 times too big, `quantity × price = total` still holds, so that rule proves nothing and a person is asked.
4. **It vaccinates itself.** After learning, it breaks its own healthy data in many ways and records what it repairs, asks about, stops or misses. A repair that goes wrong in this drill can never run without a person. Faults it misses are listed as blind spots.
5. **Every repair can be replayed.** A certificate stores fingerprints of the input, output and rules. It detects changes, but it is not a digital signature.

It uses no AI model and sends no data anywhere.

## Results

Full tables are in `report.html`. The plan, `PLAN.md`, was written before the engine.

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

## Credits

- All code here was written for this project. No code from other projects is included.
- `data/flights.csv.gz` is derived from the `nycflights13` package (CC0), which is based on US Bureau of Transportation Statistics records.
- [PipeMend](https://github.com/akshaysharma1088/pipemend) (Akshay Sharma, MIT) and [Raha](https://github.com/BigDaMa/raha) (Apache 2.0) were used only for testing and are not included.
