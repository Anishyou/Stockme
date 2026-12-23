# 003 Scoring maths

**Goal:** the numbers behind the Lab, as pure functions that can be checked by hand.
No database, no API, no model, no new dependency. Module: `stockme/evaluation/`.

## What it must answer
1. **How good was one forecast?** Brier score: `(p - outcome)²`.
2. **How good is a version?** Mean Brier score and number of events.
3. **Is it better than another?** Compare only events that both forecast. Give the
   mean paired difference and a 95% interval from a bootstrap with a fixed seed.
   Reports of the same season move together, so resample whole clusters (season
   and country), not single events. The season is the calendar quarter of the
   report. With fewer than 3 clusters or 30 shared events say that no interval can
   be given instead of inventing one. The same holds when every cluster shows
   exactly the same difference, unless the two versions agree on every event.
   - The interval is the bootstrap's standard error times Student's t. Clusters of
     unequal size count as fewer: (sum of sizes)² / (sum of squared sizes), rounded,
     and never below 2. The minimum of 3 counts actual clusters.
4. **What would the base rate have scored?** The historical share of "yes" per
   country, using only events reported before the one being scored. Start from a
   stated prior worth a fixed number of events, so early values are not 0% or 100%.
5. **Is it honest about its confidence?** Calibration: forecasts in ten equal
   groups by probability, each with count, mean forecast and share of "yes".
6. **Which model is best?** A leaderboard on the events that every listed model
   forecast. No ranking before 30 shared events and 3 clusters. Models whose
   interval against the leader includes zero are marked as tied with it. The
   intervals are widened for the number of model pairs (Bonferroni), because the
   leader is picked for its low score and part of that is luck.
7. **How many more results are needed?** An estimate for a given true difference
   and spread at 80% power, labelled as an estimate. It uses Student's t for the
   seasons that the results would fill. While the comparison is undecided the
   answer is at least one more season, never 0.

## Rules
- Probabilities outside 0-1, NaN, duplicate events and empty input are refused
  with a clear error, never scored.
- Same input, same output: no global random state, no dependence on input order.
- Fast enough for 100,000 forecasts in the leaderboard on a laptop.

## Measured in simulations
| What | Result |
|---|---|
| Interval holds the truth, 9 mixes of season sizes, 4,000 runs each | 95% to 97% |
| The same with very strong season swings, 8 mixes, 3,000 runs each | 93% to 99% |
| 94% of outcomes are yes, 30 events, 4 kinds of forecasts, 4,000 runs each | 84% to 97% |
| 94% of outcomes are yes, 150 events or more | 94% to 96% |
| Leaderboards of 10 equally good models that call one "behind" | 2.2% (56% without widening) |
| Same for 2 to 5 models | 4.5% to 5.3% |
| Real power at the estimated number of results if the spread is right (promised: 80%) | 77% to 81% |

So with few events and nearly certain outcomes the interval claims too much.

## Done when
- Every function has a test with numbers worked out by hand
- Property-style tests cover order independence and the refusals
- A simulated case shows that the interval covers the true difference about as
  often as it claims
- Lint, strict types and all tests pass
