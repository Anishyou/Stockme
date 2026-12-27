# 044 Forecasts that start by themselves

**Goal:** the owner fixes a team once, switches it on, and every covered company gets its forecast
in time without anybody pressing start. It is what `PRODUCT.md` asks for: 20 companies unattended,
no missed forecast, and about 20 practice results a week. Off until the owner switches it on.

## What the owner gets
- **Two switches,** each with a saved team and its own agreed amount:
  1. **Earnings:** one run for each report of a covered company, on the last day before it.
  2. **Weekly practice:** for each company one share price question a week, over the next week
     (022).
- **One model alone as well:** an option of each switch. It asks the control of 034 the same
  question with the same documents, right after the team.
- **What it will cost** before switching on: usual and highest for one run, how many are expected in
  the next seven days, and what that makes, beside what is left of the monthly budget.
- **A plan and a diary:** what comes next and when, what has run, and what was missed with the
  reason in plain words (no estimate, nothing to read, no room in the budget, the computer was off,
  no key).

## Rules
- **Money.** With a paid model the owner agrees to a highest amount for each run, which is kept with
  the switch. None that starts by itself may cost more. If one now could, it waits and asks for the
  new amount. The monthly budget and its lock hold as for every run. Free models never need an
  amount.
- **Once.** For each question and team at most one run starts by itself, also after a failure, a
  restart, or two loops at the same time. The database makes sure of it. If the owner has run the
  team on it already, nothing starts. The first forecast to lock counts, as before.
- **Late enough to know the news, early enough to lock.** The time window is a constant with a
  reason, stands below, and leaves room for a long run. If the app was off, it starts as soon as it
  can within the window. After the window it is missed, never late.
- **Fixed for the season.** Changing the team begins a new time: nothing from before is taken up.
  The page says that picking the best of many teams afterwards would reward luck.
- One run at a time by itself, so that a start by hand is never held up.
- Nothing else changes: same documents, prompts, lock and scoring as a start by hand. A run keeps
  whether it started by itself.
- A fake team makes made-up forecasts and shows "Test", as everywhere.

## The time windows
**Earnings:** opens at 0:00 UTC of the last day that leaves at least 12 hours before the report, and
ends 2 hours before the report. So it is open for 10 to 34 hours.
- The daily collection counts by days in UTC, so the news of that day are the newest that can be
  waited for.
- At least 10 hours, so that a computer that is on for only a part of the day gets its chance.
- Two hours are enough for the longest run and one model alone after it. The deadline itself is
  watched by the database, as for a start by hand.
- The time of a report is often a guess of the calendar source (012). The guess is the earliest
  moment of that day or, for a US report after trading, the close. A run ahead of the earliest
  moment is never too late.
- In Berlin time in winter: a German report is due from 1:00 to 22:00 the day before. A US report
  before trading from 1:00 the day before to 4:00, and one after the close from 1:00 to 20:00 **on
  the same day**.

**Weekly practice:** from the close of the last trading day of a week to 2 hours before the next
opening, for the horizon of a week and the last close as the level. It is the longest time in which
the exchange is closed, so the price cannot move away from the level while the agents work, and the
close has time to come in. A week that ends with holidays ends with its last trading day.

**Waiting for the news:** in the first half of a window it waits for the collection of that day. In
the second half it starts with what there is, because a source can be away. A share price question
also waits for the close of the week's last session, until the window ends: every company starts
from the same day, or it is missed. It looks every 5 minutes, the first time 5 minutes after the app
was started, so that a collection goes first.

## Decided while building
- **The agreed amount is also the budget of the run.** It is refused beforehand if it could cost
  more, and stopped if it would after all. The amount holds for each run, so also for one model
  alone. Never more than `RUN_BUDGET_USD`.
- **The same start as by hand.** Both go through `api/starting.py`, so a check cannot be in only one
  of them. What a person has to confirm (`confirm_unscored`) is never confirmed by itself.
- **The database** allows a run by itself only for a team that is switched on, within its amount,
  once for each question and team, and one at a time (migration 0014).
- **No estimate, no start.** By hand, a report without one can still be asked about the index. By
  itself it waits for the estimate until the window ends.
- **A report that seems to be out,** or whose time is disputed (032), gets no run by itself.
- **A moved report** gets the window of its new time, but never a second run by itself.
- **A new time begins** with another team, another model alone, or off and on. A new amount does not
  begin one. A report that had its run in an earlier time gets none from the new team.
- **One model alone** starts only after a run of the team that locked, inside the same window. The
  page takes the first judge of the team for it.
- **The diary is worked out** from the reports, the trading weeks, the switch and the runs. Only
  what was in the way at a try is stored, once for each new reason. Without such a note, "the app
  was off or busy" is the reason. Nobody knows whether a noted reason still held at the end, so it
  reads "When it was last tried, …".
- **A run that the owner started and that left no forecast** stays the owner's decision, so nothing
  starts after it. The diary shows it with that sentence. If it locked, there is nothing to say, and
  the list leaves it out.
- **A run by itself that failed** says why, that it is not tried again, and until when there is time
  by hand: to the end of the window. A run by hand can start later than that, but it may not have
  enough time to finish.
- **One model alone sets aside only what it needs to answer twice** in the monthly budget, and never
  more than the agreed amount. A first answer that does not fit then gets its second try, as by hand.
- **A run that is "at work" without anybody working on it** is ended once it has called no
  model for 15 minutes, so that it blocks no other. Three price lists that do not answer take about 9.
- **The most that seven days can cost** counts all of the agreed amount for each run of the team, also
  where less is foreseen by now, since that is what the run may spend.
- **Without news** a share price question starts on past prices alone (046). It is only missed for
  lack of something to read if there are too few of those as well. A report still needs a document.
- **"Needs you" in amber** is only for what the owner has to do: the amount, the monthly budget, a
  key, a price that is not known. Whatever can still come in by itself is "Not yet".
- **The news of all companies** are collected while the weekly switch is on, also where no report is
  near.
- **A team with an instruction (045)** can be switched on like any other. The page shows the instruction
  word for word, and the agreed amount is for the longer prompt. A single judge with an instruction is a
  team, so it can be the team but never the one model alone: the page, the service and the database
  (migration 0015) refuse that. The page never proposes a team with an instruction by itself.
- **Teams have their number** in the list of teams, the plan and the diary, because two of them can have the
  same agents.
- **In the page** it is the third part of Forecasts. A run that started by itself says so in the
  list of runs.

## Known gaps
- **"Look back by itself" (040) costs money for the same forecasts.** Each one that gets a result
  can also cost a look back, with an amount of its own. The page says so while that switch is on.
  With 20 weekly questions there are many more results than before. Each look back on a German
  company also waits for news after the result, and on the free plan of EODHD one of the two
  requests for news a day can go to that. The other one is left for the news before a forecast, so
  more of those start with older news.
- If one model alone costs more than half of the agreed amount, a first answer that does not fit may
  leave too little for a second one.
- "Can start now" on the page means that the window is open. A start can still wait for the news, or meet
  an obstacle.
- With the free plan of EODHD the news of a German company may be older than that day, because its
  calls are spread over several days. It then starts in the second half of the window with what
  there is.
- If the app was off while a report was moved to an earlier time, the diary says that the app was
  off.
- An obstacle that is gone stays in the plan until the next look, for up to 5 minutes. The open page
  loads again when somebody comes back to it, not by itself.
- No second try after a run that failed, because of the rule "once". The owner can start one by
  hand.
- The calendar of the exchanges ends with 2028 (022). No weekly question starts beyond it.

## Done when
- With fake models, both switches produce locked forecasts without a press, and results score as
  usual.
- Tests cover: the window with report times before and after trading in both countries, weekends and
  holidays, a restart in between, once only, two loops at once, the agreed amount, a full budget, a
  missing key, no estimate, no documents for a report, a moved report, a changed team, and that it is off by
  default.
- Checks, a code review, a UI review and a test in the browser are clean.
