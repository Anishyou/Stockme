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
- Agents name it as their source like any other document. It is stored with the run. The report
  page shows its title and day, not the table.

## Decided
- **In percent of the newest close, not in euros.** The level of a question counts in the shares of
  the day when it was asked. After a split, an amount in new shares beside it would mislead.
- **As paid, without adding back dividends.** A question about the price counts the fall on the day
  when a dividend goes, so the agents have to see it. The first version used adjusted closes and
  hid it: a share 5% under the level seemed to stand on it. Splits do not show. The table says so,
  and that the DAX does add dividends.
- Plain code works out every figure, in the shares of the first day, as results do (022).
- **Rather nothing than something wrong.** There is no such document if more than 3 of the 64 closes
  are missing, or if a split seems to be missing. After a real move of more than a third it is
  missing for five sessions, since that could be a split. If closes of the last days are not known
  yet, the document says how many.
- For an earnings question prices alone are no research: without any news or filing, such a run does not
  start. A question about the share price can run on them alone (046), and the page and the result say so.
- A run with documents of its own gets it as well.
- The wording for price questions has version `p2`. That for earnings stays at `1`: only the
  material grows, as it does with every new source.
- **Prices of prediction markets stay hidden.** Besides the last close of a question, only
  `sources/price_history.py` leads from stored prices to an agent, which a test checks.

## Known gaps
- Whether forecasts get better with it is not measured.
- EODHD's terms do not clearly say whether its data may be given to an AI model, see
  `GERMAN-SOURCES.md`. The document has percentages only, but the last close of a question is an
  amount.
- On the free plan of EODHD, the index often arrives on another day than the share. Then its column
  is missing, so runs of one version can differ in that, as they do in their news.
- Two versions can have read tables that end on different days. The title of the document names the
  day.
- A replay of an old quarter would get today's table. Replays are for finding bugs only.
- The last close belongs to the day of the question. For a run some days later it is that much older.
  The document goes up to the newest close.
