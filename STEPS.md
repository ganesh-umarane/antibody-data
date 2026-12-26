# How this was built, from start to finish

1. **Problem.** Checks can stop a broken file, but a person still has to find the repair. A wrong automatic repair is worse than none, because it looks healthy.
2. **Research.** Existing tools detect problems, or let a language model propose repairs. The gap chosen: how can a tool know when it has enough evidence to act alone?
3. **Real data.** 336,776 flights as 365 daily files, plus two outside test sets.
4. **Plan first.** Goals and test days were written down before the engine (`PLAN.md`).
5. **Build.** Learn rules, find every repair that fits, demand separate evidence, then decide.
6. **Development test, February to June.** Problems found and fixed:
   - "N/A" text was loaded as if it were data.
   - Yesterday's file, sent again, was accepted.
   - A real delay spike caused a false alarm. A shift confirmed by a rule now counts as real.
   - A rule that never broke was being counted as evidence.
7. **Freeze and test on unseen days.** 4 of 858 broken batches got through, all files cut short.
8. **Outside tests.** PipeMend exposed a crash on impossible dates and three bugs: a uniqueness limit that was too tight, `$1,234.50` read two ways, and `M-0123` read as a negative number. Raha showed that scattered errors are out of reach.
9. **Fix and test again.** The row-count limit was tightened, and the final version was tested on 19 other days. PipeMend and Raha were rerun, but they are no longer blind tests.

## What to do next

1. Set clean rows aside and load them, instead of stopping a whole file for a few bad cells.
2. Accept outside evidence such as change notes and exchange-rate tables.
3. Move the checks to DuckDB for files with millions of rows.
4. Run it beside a real pipeline for a month without letting it change anything.
