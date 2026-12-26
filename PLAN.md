# Test plan (committed before the engine was written)

**Problem.** A daily data feed changes shape (renamed column, new unit, new date format).
Checks can stop it, but a person still has to work out the repair. Automatic repair is risky,
because a wrong repair looks healthy.

**User.** A small data team that receives recurring files from systems it does not control.

**Claim to test.** Repairs can be applied automatically with very little wrong data, if each one needs
independent evidence and the tool stops when evidence is missing.

## Data
| Set | Use |
|---|---|
| NYC flights 2013, target days Feb-Jun | Development. Tuning allowed. |
| NYC flights 2013, target days Aug-Dec | Held out. Run once after the engine is frozen. |
| Raha tables with real errors (beers, hospital, flights, rayyan, movies_1) | Held out. Third-party data and errors. Sample rows were viewed while choosing datasets. |
| PipeMend incidents | Held out. Third-party faults. Incident titles were seen beforehand, the code was not. |

Each target day is judged by a contract learned from the 28 days before it.

## Measures
1. Fixable faults: share repaired automatically and exactly right.
2. **Wrong data loaded** (most important): any batch the tool says is safe that differs from the truth.
3. Must-stop faults: share stopped or sent for approval.
4. Untouched real days: share passed without a false alarm.

Baseline: the first Antibody prototype on the same batches.
Targets: wrong data loaded under 1% of broken batches; at least 70% of fixable faults repaired;
at least 90% of real days passed. Results are reported whether or not targets are met.
