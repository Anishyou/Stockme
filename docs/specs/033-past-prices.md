# 033 Past share prices for the agents

**Goal:** agents know where the share stands and how much it usually moves. Without that, "above
€195 in a week?" is a guess. The owner allowed it on 24 December 2026, before the first run with a
real model, so that all real forecasts are made alike.

## What agents get
- **The last close**, for questions about the share price. It is the one stored with the question,
  with its day. It never changes and is part of the locked statement. See 022.
- **How the share moved**, for every run, also about earnings: one more document of the run, last
  in the list. It has the closes of the last 64 sessions (about three months), the change over 5,
  21 and 63 of them, and the usual move from one close to the next. The home index stands beside
  it if it is stored for the same days.
- Agents name it as their source like any other document. It is stored with the run, so the report
  page shows what they knew.

## Decided
- **In percent of the newest close, not in euros.** The level of a question counts in the shares of
  the day when it was asked. After a split, an amount in new shares beside it would mislead.
- Plain code works out every figure, from adjusted closes. So splits and dividends do not show as
  moves.
- **Rather nothing than something wrong.** There is no such document if more than 3 of the 64 closes
  are missing, if none of the last 5 sessions has one, or if a split seems to be missing.
- Prices alone are no research: without any news or filing, a run still does not start.
- A run with documents of its own gets it as well.
- The wording for price questions has version `p2`. That for earnings stays at `1`: only the
  material grows, as it does with every new source.
- **Prices of prediction markets stay hidden.** Only `sources/price_history.py` leads from stored
  prices to an agent, which a test checks.

## Known gaps
- Whether forecasts get better with it is not measured.
- For documents named in the request, the estimate of the cost leaves it out. It has about 2,000
  bytes.
- EODHD's terms do not clearly say whether its data may be given to an AI model, see
  `GERMAN-SOURCES.md`. The document has percentages only, no prices.
- The last close belongs to the day of the question. For a run some days later it is that much older.
  The document goes up to the newest close.
