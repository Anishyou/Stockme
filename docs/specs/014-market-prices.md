# 014 Market prices from Polymarket

**Goal:** when a forecast locks, the price that an outside market gives the same question
at that moment is saved, so that the two can be compared later. Read-only: the project
never bets.

## Rules
- Only for `eps_beat`, and only if company, period and EPS figure of the market match
  the forecast. A market with another figure is not the same question. If in doubt, no
  price is saved, and the reason is kept.
- The price is fetched right after the lock, with a short time limit, and stored with its
  own time, the market's address and question, volume and liquidity. If it fails, the
  forecast is untouched and the gap is visible.
- **Agents never see it.** No prompt, document or claim can contain it, and nothing reads
  it before a forecast is locked.
- Prices from markets with little trading are flagged. The limit is written down here.
- A saved price never changes, in the database as well.
- The answer for a run shows the price beside its locked forecast. A run that is still
  working never mentions it.
- German companies usually have no market. That is normal and not an error.

## Done when
- Saved real responses serve the tests: a match, another figure, no market, a closed one
- Tests prove that no price can reach an agent and that a failure leaves the forecast
- Lint, strict types and all tests pass

## How earnings markets look
Seen on 24 December 2026 at `gamma-api.polymarket.com` (public, no key), in the 5 open and
1,300 closed markets, back to 2025. Shortened answers are in
`backend/tests/fixtures/polymarket/`.

- `GET /events/keyset` with the tag `earnings` lists them. It can search titles and limit
  the expected time of the report (`endDate`), so one request with the ticker is enough.
- Each is an event with one market. The title holds the ticker: "Will Pfizer (PFE) beat
  quarterly earnings?". Only since late 2026 do some name the quarter, as "Q4 2026" or
  "Q4 FY2027".
- The figure is only in the text of the rules, which is the same in 1,298 of 1,305: 'will
  resolve to "Yes" if Pfizer reports non-GAAP EPS greater than $0.74 for the relevant
  quarter in its next quarterly earnings release'. Results are rounded to the cent. The
  7 others are from 2025. Most write "-$0.18" where it is "$-0.18" now, and get no price.
- Prices are text in a list beside the outcomes "Yes" and "No". The price is the middle
  between the best bid and ask, even if these are 7 and 67 cents.
- Most open only 6 to 13 days before the report. **A forecast locked weeks earlier will
  rarely find one.**
- Of our 10 US companies, 8 have had markets. For the reports of October and November 2026
  there were 7: Microsoft, UPS, Texas Instruments, Dow, Pfizer, Verizon and JPMorgan.
  General Motors last had one in October 2025. None was found for Travelers and Columbia
  Sportswear. On the day of the check, none of the 10 had an open one.

## Decided while building
- **The same question** means all of this, else there is no price:
  - a US company, a quarter, and US dollars. Nobody is asked about others, because German
    tickers belong to other companies there: DTE is also an energy company in the US.
  - the title has one ticker in brackets, and it is ours
  - the market expects the report within 14 days of the report time in the forecast. Two
    reports of a company are much further apart. That time must also be after the lock:
    some markets stay open for weeks after the report, with a price that knows the result.
  - if the title names a quarter, it is ours. One with "FY" is not compared, because the
    company's own years differ from the calendar's. The report time decides then.
  - there is one rule, with exactly the wording above. Anything that could be a second
    one, such as an update with another figure, rules the market out. "GAAP" is our
    `gaap`, "non-GAAP" our `adjusted`.
  - the figure fits, as follows.
- **Rounding.** Companies report whole cents, so "above 1.4532" is beaten from 1.46 on,
  exactly like "above 1.45". The two are the same question. An estimate of 1.4582 is not
  the same as a market at 1.46: a result of 1.46 beats only the estimate. So the part
  below a cent is cut off, never rounded, and the rest must be equal. An estimate that the
  market has rounded up therefore gets no price. Events entered with the market's figure
  always fit.
- **What is stored** is one row for each forecast of `eps_beat`: a price with its bid, ask,
  volume and liquidity, or the reason for having none: `not_covered`, `no_market`,
  `other_question`, `closed`, `no_trades` (it shows 50% until somebody trades) or `failed`.
  Only a volume of 0 is `no_trades`, a missing one is `failed`. Polymarket leaves the
  volume out for many markets without a trade, so both mean that there was no price yet.
  The address, question and figure are also kept for a market that did not count.
- **Little trading** means less than $1,000 traded, less than $500 on offer, or more than
  10 cents between bid and ask. Anything that is not known counts as too little. One market
  in eight ended below $1,000, and the middle one at about $2,800. Above 10 cents,
  Polymarket itself no longer shows the middle as the price. The numbers are stored and the
  flag is worked out from them in `markets/prices.py`. Changing a limit once results are
  known would be cheating.
- **When.** The price is asked for once the lock is committed, by the same background task.
  It has 10 seconds, and 5 more for each of two short visits to the database. It is not
  asked for again later, since that would be another moment. The database refuses a price
  more than 5 minutes after the lock or after the report time.
- **What can take longer.** If the connection to the database freezes, saving takes as long
  as the freeze. The log then says that the price "may not be stored". The forecast is safe
  all along.
- **Many runs at once.** Requests are 0.2 seconds apart, so about 50 fit into the 10
  seconds. If more runs lock together, the rest show `failed`.
- **What the triggers do not stop:** the owner of the table can drop a trigger or rewrite a
  column with `ALTER TABLE`, as with the forecasts in spec 002. Nobody else can.
- **The run is done before the price is there.** The forecast then shows `fetching` for a
  moment, and the interface should ask again until it shows something else. `not_asked`
  means that nothing was stored: a shutdown or a missing database in those seconds, a
  forecast from before this feature, or the switch turned off.
- **Lineups of free models** (`fake:`) are only tests, so nobody is asked for a price.
- **The switch** is `SAVE_MARKET_PRICES`. As with `COLLECT_DAILY`, Docker Compose turns it
  on and it is off otherwise, so no test uses the network by itself.
- **Agents.** Prices have a table of their own, and nothing in `forecasting/` or `sources/`
  may import the code for it, which a test checks. A news article that quotes Polymarket is
  a different matter: the connector for news has to deal with that.
