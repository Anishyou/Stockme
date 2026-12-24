# 022 Questions about the share price

**Goal:** ask the agents "Will <company> close above <level> on <trading day>?", lock the
answer, compare it with Polymarket, and let the service check by itself what happened.

## Rules
- The default level is the latest known close, so "above" means "goes up". The default days are
  5, 21 and 63 trading days after that close: about a week, a month and three months.
- The rules of 002, 003, 005 and 014 hold here as well: locked before a deadline that the
  database enforces, never changed or deleted, a digest over a statement that names the exact
  question, one counting run per version, late ones never scored.
- Rows, digests, prompts and API answers for earnings stay as they are.
- Judges never see a price of a prediction market, and never each other.
- No figure is typed in. The level is the latest close or one that the owner picks; the result
  comes from the stored daily prices (spec 021).

## How it is stored, and why
Until now runs, forecasts and results all pointed at `earnings_events`. Three ways were weighed:

1. **Price questions as rows of `earnings_events`.** Refused. Period, basis and report time would
   be empty or lies, and every query about reports would have to filter them out.
2. **A second, empty-able column beside `event_id`** in runs, forecasts and everything after them.
   Works, but each further kind adds a column to each table and a case to each query.
3. **One small table above both (chosen).** `subjects` holds only a number and a kind,
   `earnings` or `price`. `earnings_events` and `price_questions` both take their number from it,
   so a number means one thing only. `runs.event_id` and `forecasts.event_id` keep their name
   and their values and now point at `subjects`.

So no existing row, statement or digest changes, and whatever counts "per event" (first run of a
version, scoring, cost) works for both without knowing the difference. A third kind, such as the
day of an IPO, needs its own table with its deadline, one branch in the trigger
`lock_forecast`, its prompts and its result. It does not touch the two that exist.

- `price_questions`: company, day, level, whether the level is the last close or was chosen, the
  last close with its day, currency, horizon, `lock_before`, `closes_at`. Triggers refuse every
  change, so the level cannot move once agents have seen it. The same company, day and level
  exist once.
- `price_results`: the close of that day, how many shares one share has become since the level
  was set, the currency and the source. Facts, never a yes or no. Numbered, with a reason for
  each correction, as in 005.
- In `forecasts`, `report_at` holds the deadline of either kind. Its name stays, because
  statements and API answers use it.

## What exactly is asked
- **The close** is the official closing price on the home exchange, as published that day: New
  York (NYSE or Nasdaq) in US dollars, Xetra in euros.
- **Exactly the level is a no.**
- **Splits.** The level counts in the shares of the day of the last close. If one share has become
  two by the day asked about, the close is doubled before it is compared.
- **How a split is noticed.** The source of 021 does not name splits, but it changes the adjusted
  closes of all earlier days. The ratio of paid to adjusted price on both days gives the number:
  close to 1 means dividends only (up to 15% of the price), close to a usual ratio (1.5, 2, 3, 4,
  5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50, or one for that many) means a split. Anything else is not
  guessed, and no result is recorded.
- **Every split has to fit the price of its own day.** The closes are compared from one stored day to
  the next. Counted in the same shares, a price that moves by more than about a third in one step
  does not fit (`jumped`), and there are two reasons:
  - **A split is missing.** The price halved, but the source has not worked it in yet. The result
    waits until there is a close five sessions after the jump. If there still is no split then, the
    move was real, and the result is recorded. One close would be too thin: how soon the source
    follows a split is not known, and a result that is stored too early would be silently wrong.
  - **A split never happened.** The source only renews the last 360 days. After a split, older days
    keep adjusted closes in the old shares, so between the last old day and the first renewed one
    there seems to be a split, although the price stood still. Nothing is recorded, a `recheck`
    says why, and the result that is there stays.
- **Dividends are not added back.** On its ex-day a share falls by about the dividend, and that
  counts against "above". It is the price that everybody sees, and what Polymarket compares.
- **A day without a close**, such as a halt or an exchange that stays shut unexpectedly: no
  result, for good. Never the close of another day, since that would be another question. The
  forecast is then counted under "result missing".

## Trading days
`questions/calendar.py` has the holidays of both exchanges for 2026 to 2028. They were compared
by code on 24 December 2026, but **neither original page was opened:**
- **New York:** all three years equal the calendar of the NYSE of 23 December 2025, as quoted by a web
  search. The page itself, "NYSE Group Announces 2026, 2027 and 2028 Holiday and Early Closings
  Calendar" at ir.theice.com, was blocked.
- **Xetra:** equal to the rule quoted from the calendar of STOXX (1 January, Good Friday, Easter
  Monday, 1 May, 24, 25, 26 and 31 December, without weekends), with Easter worked out
  independently. Deutsche Boerse itself was only quoted for the end of 2026, and says that future
  years may change.
- **Both:** independently, a reviewer compared them with the package exchange_calendars 4.13.4 (XNYS
  and XETR). Every trading day of 2026 to 2028 is the same.

A question can only name a trading day in this table. After 2028 the table refuses instead of
guessing. A wrong holiday cannot produce a wrong score: the question about it finds no close and
stays without a result.

## Deadline and horizon
A forecast made an hour before the close is worth nothing beside one made three weeks earlier. So
the horizon says how many sessions still have to open **when the forecast locks**, and the
deadline keeps that true:

| Horizon | Sessions still to open | Default day | Deadline: the opening of the |
|---|---|---|---|
| `week` | 3 to 9 | 5th after the last close | third-last session |
| `month` | 10 to 30 | 21st | 10th-last |
| `quarter` | 31 to 70 | 63rd | 31st-last |

- The last session is the day asked about. A weekly question for a Friday has to lock before the
  opening on Wednesday.
- **"Goes up" locks earlier.** If the level is the last close, at most two sessions may have ended
  between that close and the lock, or "goes up from here" slowly turns into "stays above". So the
  deadline is the opening of the **third session after the last close**, or the one in the table
  if that comes first. The close of that third session would be too late: once it trades,
  everybody sees the price of a third day. For the default week both moments are the same. The
  days are counted from the last close and not from the asking, because prices can be late.
- Somebody who picks another level gets the deadline of the table, up to 11 of 21 or 32 of 63
  sessions later. What the price says by then is taken into account when it is scored, see below.
- Horizon, deadline and closing time are worked out when the question is created, and stored. A
  day that is nearer than three sessions or further than 70 is refused.
- The horizon is fixed when the question is asked. Scores are never mixed across horizons.
- The last close has to be from one of the last two sessions that have ended. Older prices mean
  that nothing was collected, and "goes up" would mean something else. On the free plan of 021 a
  close can be three days late. "Collect now" fetches it at once, as long as calls are left.

## What agents are told
- The roles stay. The wording is new and lives in `forecasting/price_prompts.py`, with a version
  of its own, `p2` since 033. Earnings keep version `1`. `tests/test_earnings_unchanged.py` compares every
  earnings prompt and statement with a copy from before this change.
- They get the company, the day, the level, the last close with its day, and the rules above. Both
  kinds of level read alike. How the share moved before comes as a document, see 033.
- **Why the last close.** "Above $420?" is hard to answer without knowing whether the share trades at
  330 or 430. `PRODUCT.md` lists prices up to the day before among the dated sources. The owner
  allowed past share prices on 24 December 2026. Prices of **prediction markets** stay hidden: those
  are somebody else's forecast of the same question. A close is a fact.
- **Which close.** The one stored with the question. It had ended and was known when the question
  was asked, so also at the start of every run. It never changes, and it is in the statement, so
  the digest covers it.
- **A split between the question and the lock** cannot set the two apart: level and last close both
  count in the shares of that one day, and agents are told so. A newer close, read at the start of
  a run, would have to be converted first, and that is where a mistake would slip in.
- **The price of that:** for a run weeks after the question was asked, this close is weeks old. Its
  day stands beside it. In return, all versions answer from the same figure.
- They are not told that a level comes from Polymarket.

## Results
- Every hour, plain code looks for questions whose day has ended and that have no result, reads
  the close and records it. No model and no network are involved. The database refuses a result
  before the closing time.
- It never gives up: a close may be days late, and "not there yet" cannot be told from "no trading
  that day". Until then the state is `result_missing`.
- `POST /api/price-questions/{id}/recheck` with a reason reads the stored close again. If the
  source has corrected it, the new figure becomes a correction. No figure can be sent. If the
  shares may have been split and nobody can tell, it says so in `note` and changes nothing.

## Polymarket
Seen on 24 December 2026, with 7 requests, in 223 events. There are two families for shares:

- **"Above ___"**, one yes-or-no market for each level:
  - "Will Apple (AAPL) close above ___ end of December?": the last trading day of the month, about
    13 levels, opens on the last Friday of the month before.
  - "Will Apple (AAPL) finish week of December 21 above___?": the last trading day of that week,
    opens on the Friday before.
  - "Microsoft (MSFT) closes above ___ on December 24?": one named day, opens the day before.
- **"Closes week of Dec 21 at ___?"**: ranges such as $315-$320. Adding them up would give a chance
  for a level, but nobody traded that question. They are not used.
- Nothing asks about three months. "What will Apple hit" is about touching a price on the way, and
  "NVIDIA above ... by" about any day until then. Both are other questions.
- Open ones exist for 12 shares. Of our 10 US companies only **Microsoft** is among them, and no
  German one.
- Most levels have little or no trading: the middle market had about $110 (weekly) and $290
  (monthly). Many will be flagged as thin or have no price.

**The same question** means all of this, else there is no price:
- a US company and US dollars, and the title has one ticker in brackets, which is ours
- the title has one of the three forms above, and the rules start with the matching sentence,
  word for word, followed by "If the two specified prices are exactly equal ... No"
- there is one rule and no second one, as in 014
- the day that the rule means is ours. It is worked out with our calendar, not read from
  `endDate`, which is wrong in some weeks with a holiday
- the level is equal to the last digit

**One difference is accepted.** Until July 2026 they resolved by the official close, since then
by the last one-minute price of Pyth, a price service. The two differ by cents, which matters only
if the share closes within cents of the level. If the share does not trade at all that day, they
pay 50-50 and we record nothing. Splits, dividends and equal prices are treated alike.

**Picking one of their questions.** `GET /api/companies/{id}/market-questions` lists the open ones
that can still be asked here: day, level, horizon and whether anybody has traded yet. It never
returns a price, volume or link, says that prices are held back, and nothing of it is stored. Such
a day and level then make an ordinary question.

The price itself is fetched after the lock, by the same code and with the same limits as in 014.

## Scores and the Lab
- `question=closes_above` also needs `horizon`. `level` is `last_close` unless said otherwise. The
  two kinds of level are never mixed: "above a level far below the price" is easy and says nothing
  about "goes up".
- **The forecaster to beat knows the price and nothing else.** A share of yes cannot be the measure
  here: whoever locks two sessions later knows whether the share is already above the level, and
  that alone beats any fixed share. So plain code answers each question from what everybody could
  know at the lock (`questions/price_only.py`): the chance that a share without a direction gets
  above the level by the day, from
  - the close of the last session that ended before the lock,
  - the sessions that are left until the day, and
  - how much the share moved a day over the 60 sessions before. At least 40 of these changes have
    to be known. A change that does not fit the splits is unknown, see above. That also leaves out
    the rare day on which a share really moves by a third.

  Daily changes are taken as logarithms and as normally distributed. Everything counts in the
  shares of the level, across splits. It works for chosen levels as well.
- **It is worked out when the Lab reads,** from the stored closes. Nothing of it exists at the time
  of a run, so no agent can see it. It never uses a close from after the lock. If the source
  corrects a close, the baseline follows, as a result does.
- **In the API it stands under `base_rate`,** as the base rate of earnings does.
- **Some forecasts have no baseline.** `without_base_rate` counts them, by reason:
  - `during_trading`: locked while the exchange was open. Such a forecast may have seen the price
    of that moment, and only closes are stored. Half a session of head start is enough to look
    skilled, see the table below. So **a run that should count against the baseline has to lock
    outside trading hours**: 15:30 to 22:00 in Germany for US shares, 9:00 to 17:35 for German ones.
    It still has a score and can be compared with other versions.
  - `closes_missing`: the last close before the lock is not stored, or too few before it.
- **Two forecasts are only compared if they could know the same.** Both have to lock after the same
  number of sessions since the last close, and both while the exchange was open or both while it
  was closed. The others are left out of `compare` and `leaderboard` and counted as
  `different_sessions`.
- **What counts as a cluster.** Two questions about the same share, a day apart, share most of
  their days, and all shares move with the market, in both countries. So neither the question
  nor the share is independent. Questions are put together by when their day falls, in blocks
  several times longer than the horizon: a calendar month for a week, a quarter for a month, a
  year for three months. US and German shares share a block, unlike in 003, where it is about
  earnings.
- **What follows:** at least three blocks are needed for any verdict. That is three months for the
  week, three quarters for the month and **three calendar years for three months**. More questions
  within a block do not shorten this. The weekly question is the one that teaches quickly.
- **Tried out** with invented prices: 20 shares that follow a common market, a question about each
  every week, and two forecasters that are equally good, one always at 60% and one at 40%. A
  95% interval should miss the truth, which is no difference, in about 5% of cases:

| Horizon | Length | Each question alone | Each calendar week | Blocks as above |
|---|---|---|---|---|
| week | 6 months | 42% | 5% | 4% |
| week | 12 months | 38% | 6% | 6% |
| month | 12 months | 63% | 40% | 6% |
| month | 24 months | 67% | 36% | 8% |
| quarter | 3 years | 87% | 62% | 5% |
| quarter | 5 years | 75% | 58% | 6% |

  With 400 rounds each, the last column is right to about 2 points, the others are rougher. Real
  markets are less tidy than this, with calm and wild years.

- **Tried out as well:** the same 20 shares, now with calm and wild times, sudden news and a rise of
  8% a year, over 12, 24 and 60 months. Several forecasters without any skill against the
  baseline, with the code of the app. How often do they get the verdict "better"? By luck it should be about
  2.5%, and 2.5% for "worse". 200 rounds each, so right to about 2 points:

| Lock | Last close only | Last close, and knows of the 8% | Knows the price at the next opening | Knows the price in mid-session |
|---|---|---|---|---|
| week, right after the last close | 0% | 4% | 34% | 79% |
| week, two sessions later | 2% | 3% | 50% | 93% |
| month, right after | 0% | 9% | 18% | 38% |
| month, two sessions later | 1% | 10% | 23% | 54% |
| month, 11 sessions later (chosen level) | 2% | 9% | 23% | 60% |
| quarter, right after | 0% | 3% | 10% | 23% |
| quarter, two sessions later | 1% | 4% | 12% | 33% |
| quarter, 32 sessions later (chosen level) | 1% | 5% | 15% | 41% |

  - The first two columns are what the baseline is for: late locks no longer look like skill. To
    know that shares rise in the long run is worth a little over months.
  - The last column is why a lock during trading has no baseline.
  - The third column stays as a gap: overnight, the price moves without a close. Agents get no such
    price, but an article can name one.
  - Two versions without skill, one locking right after the close and one two sessions later: the
    later one was "better" in 100% (week), 76% (month) and 6% (quarter) of the rounds. That is why
    they are no pair.
- **Two more without news can look "better".** The independent review of 022 simulated them for the
  week:

| Forecaster | Asked and locked | 12 months | 24 months |
|---|---|---|---|
| Gives recent days more weight when it works out how much a share moves | two sessions after the last close | 9% | 21% |
| Knows that shares rise by 8% a year | about a level 2 standard deviations above, right after the last close | 7% | 17% |

  Others at that distance were at 0 to 5%. The first knows a little better how much a share moves, the
  second in which direction shares drift in the long run. Neither knows anything about the company.
  The more questions there are, the smaller a difference is enough for a verdict. **So
  read the size of the difference, not only the verdict.** `compare` and the scoreboard give both,
  with an interval.

## API
- `POST /api/companies/{id}/price-questions` with `horizon`, or with `day`, and `level` if it is not
  the last close
- `GET /api/price-questions` (`company_id`, `upcoming`), `GET /api/price-questions/{id}`
- `POST` and `GET /api/price-questions/{id}/runs`, as for events
- `POST /api/price-questions/{id}/estimate` with the agents: the cost, and whether a run could
  start. Until 032 it was a `GET` for a saved lineup
- `GET /api/price-questions/{id}/results`, `POST /api/price-questions/{id}/recheck`
- `GET /api/companies/{id}/market-questions`
- A preview, fixed words for refusals and more in the list: `docs/specs/027-price-list.md`
- `GET /api/runs/{id}` names the `kind` and, for a price run, the `price_question`. `event_id` is the
  number of the report or of the price question
- `GET /api/lab/...` with `horizon` and `level`
- Runs count towards the monthly budget as all others do.

## The daily prices (021)
- `questions/closes.py` describes what is needed, and `closing_prices.py` of 021 has it. `main.py`
  hands the module over. Without it, `POST .../price-questions` answers that no source of daily
  prices is set up.
- `closing_prices.closes_between` was added for the baseline: all stored closes of some companies in
  one query.
- A company with a question that can still be forecast has its news fetched first
  (`something_ahead()`). Its prices need nothing special: whoever waited longest comes first, so a
  close arrives after three days at most.
- 021 stores the closes of about 360 days with the first fetch, so a baseline is there from the first
  question on.
- 021 has the rule that nothing that builds prompts imports `closing_prices`. The engine still only
  sees the question with its last close. Since 033, a document on past prices comes beside it.

## Done when
- A test goes from a question to a locked forecast, a close and a score, without a hand on it
- Tests prove: the deadline and the question hold against raw SQL, earnings prompts and
  statements are unchanged, no market price is visible before the lock or reaches an agent, the
  baseline uses nothing from after the lock, and forecasters without skill do not look skilled
- Lint, strict types and all tests pass

## Decided while building
- The Lab leaves out `horizon` and `level`, and a market price leaves out `day` and `level`, where
  they mean nothing. So answers about earnings stay the same to the letter. `GET /api/runs/{id}`
  has two new fields, `kind` and `price_question`.
- In `ForecastOut`, `eps_basis` can now be empty. The interface got a few small changes for that.
- A level more than ten times above or below the last close is refused as a slip of the hand.
- News are collected daily for a company with an open price question, as for one with a report
  ahead.

## Known gaps
- For the holidays, neither original page was opened, see above.
- **Splits are only guessed from prices.** These cases go wrong or stay open:
  - A small stock dividend, such as one share for ten, looks like a cash dividend and counts as
    one. A small spin-off as well: the fall in price counts against "above".
  - A special dividend or a spin-off of about a third of the price looks like three for two. The
    close is then multiplied by 1.5, and the answer can be wrong.
  - Five for four and four for three are no usual splits here, so such a question never gets a
    result.
  - A split and a dividend of more than 9% on the same day give no result. Neither does a split on a
    day when the price also moves by more than about a quarter down or a third up.
  - A day that is stored, but that the source later sends without volume or in an unusable form, is
    not renewed any more and keeps its old adjusted close. After a later split or a large dividend it
    fits neither neighbour, and that can block the result of a question for ever.
  - A split that the source works in later than five sessions after it: the fall then counts as real.
    Only a `recheck` corrects it.
  - Three for two on a day when the share also rises by more than a tenth, if the source is late with
    it: the price then falls by less than a quarter, so nothing looks odd.
  - Results of questions whose last close is older than about a year cannot always be checked again.
  - A split between the last stored close and the question: the level is still in old shares when it
    is set. The result counts it right once the source has worked the split in, but "goes up" was
    asked from a price that nobody pays any more. The baseline counts it right as well.
- Within one session, a forecast that locks near the close knows more than one near the opening. They
  still count as a pair. If one version always ran later in the day, that would look like skill.
- After the price moved overnight, a forecast could know it from an article, see the table above.
- On a day with half a session, the exchange counts as open until the usual close.
- If the source corrects a close later, the result only changes with `recheck`.
- The chat does not know price questions. They have their own estimate instead.
- The Lab does not score Polymarket's price itself, for earnings neither.
