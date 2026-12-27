# 044 Forecasts that start by themselves

**Goal:** the owner fixes a team once, switches it on, and every covered company gets its forecast in time
without anybody pressing start. It is what `PRODUCT.md` asks for: 20 companies unattended, no missed
forecast, and about 20 practice results a week. Off until the owner switches it on.

## What the owner gets
- **Two switches,** each with a saved team and its own agreed amount:
  1. **Earnings:** one run for each report of a covered company, on the day before it.
  2. **Weekly practice:** for each company one share price question a week, over the next week (022).
- **One model alone as well:** an option of each switch. It asks the control of 034 the same question with
  the same documents, right after the team.
- **What it will cost** before switching on: usual and highest for one run, how many are expected in the next
  seven days, and what that makes, beside what is left of the monthly budget.
- **A plan and a diary:** what comes next and when, what has run, and what was missed with the reason in
  plain words (no estimate, nothing to read, no room in the budget, the computer was off, no key).

## Rules
- **Money.** With a paid model the owner agrees to a highest amount for each run, which is kept with the
  switch. None that starts by itself may cost more. If one now could, it waits and asks for the new amount.
  The monthly budget and its lock hold as for every run. Free models never need an amount.
- **Once.** For each question and team at most one run starts by itself, also after a failure, a restart, or two
  loops at the same time. The database makes sure of it. If the owner has run the team on it already,
  nothing starts. The first forecast to lock counts, as before.
- **Late enough to know the news, early enough to lock.** The time window is a constant with a reason, stands in
  the spec, and leaves room for a long run. If the app was off, it starts as soon as it can within the
  window. After the window it is missed, never late.
- **Fixed for the season.** Changing the team begins a new time: nothing from before is taken up. The page says
  that picking the best of many teams afterwards would reward luck.
- One run at a time by itself, so that a start by hand is never held up.
- Nothing else changes: same documents, prompts, lock and scoring as a start by hand. A run keeps whether
  it started by itself.
- A fake team makes made-up forecasts and shows "Test", as everywhere.

## Done when
- With fake models, both switches produce locked forecasts without a press, and results score as usual.
- Tests cover: the window with report times before and after trading in both countries, weekends and
  holidays, a restart in between, once only, two loops at once, the agreed amount, a full budget, a missing
  key, no estimate, no documents, a moved report, a changed team, and that it is off by default.
- Checks, a code review, a UI review and a test in the browser are clean.
