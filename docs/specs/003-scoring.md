# 003 Scoring maths

**Goal:** the numbers behind the Lab, as pure functions that can be checked by hand.
No database, no API, no model, no new dependency. Module: `stockme/evaluation/`.

## What it must answer
1. **How good was one forecast?** Brier score: `(p - outcome)²`.
2. **How good is a version?** Mean Brier score and number of events.
3. **Is it better than another?** Compare only events that both forecast. Give the
   mean paired difference and a 95% interval from a bootstrap with a fixed seed.
   Reports of the same season move together, so resample whole clusters (season
   and country), not single events. With fewer than 3 clusters say that no
   interval can be given instead of inventing one.
4. **What would the base rate have scored?** The historical share of "yes" per
   country, using only events reported before the one being scored. Start from a
   stated prior worth a fixed number of events, so early values are not 0% or 100%.
5. **Is it honest about its confidence?** Calibration: forecasts in ten equal
   groups by probability, each with count, mean forecast and share of "yes".
6. **Which model is best?** A leaderboard on the events that every listed model
   forecast. No ranking before 30 shared events. Models whose interval against the
   leader includes zero are marked as tied with it.
7. **How many more results are needed?** An estimate for a given true difference
   and spread at 80% power, labelled as an estimate.

## Rules
- Probabilities outside 0-1, NaN, duplicate events and empty input are refused
  with a clear error, never scored.
- Same input, same output: no global random state, no dependence on input order.
- Fast enough for 100,000 forecasts in the leaderboard on a laptop.

## Done when
- Every function has a test with numbers worked out by hand
- Property-style tests cover order independence and the refusals
- A simulated case shows that the interval covers the true difference about as
  often as it claims
- Lint, strict types and all tests pass
