# 021 News and closing prices from EODHD

**Goal:** news with full text for German companies, and the daily closing prices of all
companies and their home indices, without anybody typing something in. Built on the shared
layer of spec 006.

## Rules
- **News** are documents of kind `news`: the whole article, its time in UTC, and its link as
  address. Tickers are `BAS.XETRA` and `VZ.US`. SAP and Deutsche Bank are the exception, see
  spec 030.
- **If Finnhub is switched on as well,** US news come from there and EODHD only covers
  Germany. The same article never takes the room of a run twice.
- **Prices** go to a table of their own, `daily_prices`: company or index, trading day, close,
  adjusted close, currency, source and time of the fetch. Rows never change, in the database
  as well. A changed value is a new row.
- **Prices reach agents in two ways only,** see 033: the last close that is stored with a question,
  and a document on how the share moved. They are not in `source_documents`.
- **`close_on` never guesses.** Without a close for exactly that day, the answer is None.
- **A daily allowance** limits the calls, because the free plan has 20 a day. It holds
  across restarts, is shared out fairly, and keeps a part for prices.
  `GET /api/sources` says what is waiting because of it.
- **The key** `EODHD_API_KEY` switches both on. EODHD only takes it in the address. That is
  the one exception to "keys never in an address" in spec 006, see below.

## Done when
- Tests prove the rules above, with shortened real answers as samples
- Lint, strict types and all tests pass

## Not part of this
The earnings calendar, which is only in a paid plan of EODHD.

## The key in the address
EODHD's documentation knows no other way than `?api_token=...`, so spec 006 is broken here on
purpose. What keeps the key from getting further, each with a test in `test_eodhd_key.py`:
- Only the shared client (`client.py`) puts it into the address, at the last moment. The
  connectors never hold an address with a key.
- It goes to `eodhd.com` over HTTPS and to no other host. **Redirects are refused,** also
  within EODHD.
- No error names an address, and no exception of httpx hangs on ours, since those carry the
  whole request.
- The request logs of httpx and httpcore are off, whatever level the rest of the log has.
- An article that contains the key is not stored, also if the key is written as in a link
  (`%2E` for the dot). A test looks through all tables, answers of the API and logs after every
  kind of answer. The key `demo` is not looked for: it is public, and part of "democracy".
- The local variables of a traceback can hold the address with the key. **So no error tracker
  that sends local variables (such as Sentry by default) may be added** without switching
  that off.

What stays: EODHD itself, and whoever runs a proxy that opens HTTPS, can read the key in their
own logs. It should be used for nothing else, and be replaced if in doubt.

## What EODHD sends
Seen on 24 December 2026 with its public key `demo`, which only answers for a few US symbols.
Shortened samples are in `backend/tests/fixtures/eodhd/`. The words of the articles in them are
invented, because the articles belong to their publishers and this repository is public.

- **News:** a list, newest first, with `date`, `title`, `content`, `link`, `symbols`, `tags`
  and `sentiment`. All times were in UTC (`+00:00`). There is no id and no publisher.
  Titles and links are written for HTML (`&amp;`), the text has line breaks instead of tags.
- One request gives at most 1,000 items, however long the time asked for. For Amazon that was
  29 days. Half of the texts had less than 3,500 bytes, one in thirty more than 15,000. Some are
  cut off by EODHD and end with "Continue Reading".
- **Prices:** `date`, `open`, `high`, `low`, `close`, `adjusted_close` and `volume`. `close` is
  what was paid: Apple goes from 499.23 to 129.04 with its split in August 2020.
  `adjusted_close` changes for all earlier days with each dividend and split.
- Weekends are simply missing. A wrong key gets status 401, a symbol that the plan does not
  cover 403, both without an address in the text.
- **Indices** are `GSPC.INDX` (S&P 500, without dividends) and `GDAXI.INDX` (DAX, dividends
  included, as it is usually quoted). Both are from the documentation: `demo` gets 403.

## Decided while building
- **US news come from Finnhub if it is on.** It has no daily limit that matters, and every
  call saved goes to a German company, which has no other source. The price is that agents
  then read summaries of US articles, not whole ones.
- **The same article from both** can only meet if the Finnhub key was added later. Then a run
  takes the one with the longer text. They count as the same if the titles have the same
  letters and digits, less than 24 hours apart. The links cannot tell, because Finnhub gives
  its own. Such a copy is not listed under `left_out`, since nothing is lost.
- **Left out,** with a line in the log that says how many of each:
  - items without a title, a link or a time with its time zone, or that contain the key
  - lists: items with more than 10 different US symbols, such as "Most active stocks". They
    were 11% of Amazon's news, and half of them named Amazon only once.
  - advertising for market studies, see spec 030
  - items that name a prediction market, items dated in the future, and the same words within
    24 hours, all as in spec 013
- **An article longer than 15,000 bytes** is cut there and says so. That is a quarter of what a
  run gets of news. Otherwise a single one could take nearly all of it. The company's own results
  statements are kept up to 100,000 bytes, and up to 135 days further back than other items (039).
- **The id** is a hash of the link without the parts that only track readers. Nothing else in
  the link is changed.
- **Midnight sharp** in the time zone it is written in is taken for a mere date, so it counts
  from the end of that day.
- **Closing prices** are stored once their day is final: from 18:00 in New York and from 21:00
  in Berlin. Always the past 360 days are asked for, since the free plan has one year and it
  costs the same. A dividend therefore adds about 250 rows for one company.
- **Days without trading:** EODHD can fill holidays with the price of the day before and a
  volume of 0. Those are not stored, because that would be a neighbour's value. For an index
  the price must have stood still as well.
- **Reading prices:** `stockme/closing_prices.py` has `close_on`, `latest_close` and
  `index_close_on`. If there are several rows for a day, the newest counts. Nothing in
  `forecasting/` or `sources/` may import it, which a test checks, but the connector itself and
  `price_history.py` (033).
  Articles can still quote a share price. That is news, and stays.

### The daily allowance
- `EODHD_DAILY_CALLS` is what the plan has (20). Half is for prices, half for news, and neither
  may touch the other's half. With 2 or 3, one is for prices.
  `EODHD_NEWS_CALLS` is what one request for news counts: 5, as seen with a real key.
- **On the free plan that means:** two companies get news each day. And 10 prices a day for
  20 companies and 2 indices, so a close arrives up to three days late, but none is ever missed.
- **Who comes first for prices:** whoever had no turn for the longest time. Companies and
  indices stand in one line, and a report ahead makes no difference.
- **Who comes first for news:** companies that never had a turn or had none for 14 days, then one that
  waits for the news after a result, then those with a report ahead, then the others. In each group the
  longest wait comes first. The turn after a result is only there while somebody can use it, and at most
  once a day (040).
  Companies with an open question about their price (022) count as having a report ahead.
- **The longest wait for news** on the free plan, if every request succeeds. Simulated for every
  number of companies with a report ahead:

  | Companies | A request counts 5 | If it ever counts 10 |
  |---|---|---|
  | 20 (without Finnhub) | 14 days, with a report ahead 10 | 20 days |
  | 10 (German ones, US news from Finnhub) | 14 days, with a report ahead 5 | 14 days, with a report ahead 10 |
  | 20, with a turn after a result every day | 14 days, also with a report ahead | 20 days |
  | 10, with a turn after a result every day | 14 days, with a report ahead 9 | 14 days, also with a report ahead |

  More companies wait longer: one day more for each two. With 10 calls it would be one day for
  each, and with 20 companies a report ahead would no longer help.
- **A failed request counts as a turn,** or a company that always fails would hold up all others.
  An index that fails is asked again an hour later, not with every company.
- **"Collect now" jumps the line,** but not the limit. A price that was asked for today is not
  asked for again. The home index comes along if its wait is as long and a call is left for it.
- **After a refusal or a useless answer,** nothing more is sent for that company and purpose
  until 00:00 UTC, and "Collect now" says so. What could not be stored is asked for again, at
  the price of another request.
- Each request is written to `counted_requests` before it is sent, so neither a restart nor a
  crash forgets it. The day is the one in UTC, as at EODHD.
- **What counts:** an answer, an unknown symbol (404), and a request without any answer, because
  it may have arrived. Other refusals are free, as EODHD says. Nothing is tried twice in a
  row, since every try can count. The daily collection tries again an hour later.
- **What was never sent** counts nothing and is no turn: EODHD asked for a longer pause, no
  connection, a key that cannot be sent, an address outside `eodhd.com`. The next company
  would fare the same, so the daily collection stops until an hour later.
- If EODHD says that nothing is left (402), both halves are closed for 6 hours. Then one request
  tries again.
- `GET /api/sources` has `allowance` for each source: calls a day, spent, calls for one
  request, and the names that are waiting because of it, the next one first.

## Known since the first real key
Used on 24 December 2026, on the free plan:
- One request for news counts 5 calls, one for prices 1.
- 360 days of prices are accepted, for `SAP.XETRA` and for its home index.
- German companies have between 37 and 102 items in three months, in English, under `.XETRA`. SAP
  and Deutsche Bank have theirs under `SAP.US` and `DB.US`. See spec 030 for all numbers.

## Still unproven
- the prices of the other German companies, and the S&P 500 (`GSPC.INDX`)
- what refusals count, and what EODHD answers when nothing is left
- whether holidays are filled as described, also for an index with a volume
- how soon do adjusted closes follow a split? Spec 022 waits five sessions after a jump before it
  takes it for real
- whether EODHD's terms allow giving its articles to AI models. Its free plan is for
  personal use only

## Known gaps
- A company with more than 1,000 items since its last report misses the oldest ones.
- A large company fills the share of a run with about 18 articles, which can be a single day.
- With the same article under another title, both copies are taken.
- Closes older than 360 days are not renewed, so their adjusted ones stay as they were.
- If a company changes its ticker, the prices under both names are one series.
- An article that really came out at midnight UTC is dated a day late.
- If storing fails after EODHD has answered, the calls are spent.
- A bare `<` in a text can be taken for HTML, and what follows it is lost.
