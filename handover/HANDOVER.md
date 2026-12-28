# Handover, 28 December 2026

Everything a new session needs to continue. Update this file when a milestone ends.

## In short
The owner asked on 27 December 2026 to finish the product. All that could be built without a real model,
a new key or another season is built and merged. What is left mostly waits for the owner or
for time. A few checks further down wait for neither.

**Built last:** forecasts that start by themselves (044), testing an idea from the Lab (045), and what got
in the way when somebody used the whole app from an empty database (046). The app runs on the owner's
computer, on ports 8480, 8400 and 5480.

**Waits for the owner**
- A new Anthropic key with a spending limit, because the present one was pasted into a chat. Then the
  first run with a real model. Ask before it: it costs money and needs a monthly budget.
- A Finnhub key, if wanted. Without it, earnings dates and estimates are typed in, and the switch for
  earnings (044) has little to start.
- A key for company reports, and a written yes of the provider to private use: `REPORT-SOURCES.md`.
- The open questions further down.

**Waits for time:** Kalshi in January, the first real season, and calibration for each season.
**Not tested:** Safari, Firefox, a real phone, a real screen reader.

## State
Version 1 runs from start to end with free fake agents, for earnings reports and for share
prices: ask, prepare a run, watch it lock, get the result, compare versions. **No real model has
been called and no real season has begun.** Each part has a spec with the same number in
`docs/specs/`.

| Part | State |
|---|---|
| 001 to 003 Foundation, forecast engine, scoring maths | Merged |
| 005 Results and Lab, 018 facts for the screens | Merged |
| 006 Shared layer for data sources | Merged |
| 012 Earnings dates and estimates, 013 news | Merged, built without a Finnhub key |
| 014 Polymarket prices | Merged. Never shown to agents |
| 007 Chat to lineup, 015 its facts | Merged |
| 009 The first 20 companies | Merged |
| 010 Monthly budget | Merged. Set in the interface |
| 008 Run screen, 016 Reports, 017 Lab | Merged |
| 019 Landing page and Coming next | Merged. Not online |
| 021 News and closing prices from EODHD | Merged. First used with a real key on 24 December 2026 |
| 030 German news, after the first real answers | Merged |
| 022 Questions about the share price | Merged. Its screens are 025 |
| 023 Invest preview | Merged. Play money only, not published |
| 025 Screens for price questions | Merged. Under Forecasts, "Share prices" |
| 027 Facts for the price screens | Merged. Used by 025 |
| 029 Models straight from Anthropic | Merged |
| 031 Interface fixes after a design review | Merged |
| 032 Before the first paid runs | Merged |
| 033 Past share prices for the agents | Merged |
| 034 Our agents, Polymarket and one model alone | Merged. Its screens are 035 |
| 035 Redesign: ask in one row, see who says what | Merged |
| 011 SEC filings | Declined by the owner. The branch `factory/011-edgar` stays unmerged |
| 036 to 038 README, mocked first run, the light and blue look | Merged |
| 039 What changed since last quarter | Merged. No real model has done it yet |
| 040 Looking back after a result | Merged. No real model has done it yet |
| 043 A run keeps which stored documents it left out | Merged. See spec 006 |
| 044 Forecasts that start by themselves | Merged. Two switches, both off. No real model has run by itself yet |
| 045 Testing an idea from the Lab | Merged. No real model has followed an instruction yet |
| 046 Before real use | Merged. "Use Claude for all agents" has not met a real key yet |
| 049 Last words, after a test of the whole app | Merged |

## Before the first season
1. **Finnhub key.** Free, set as `FINNHUB_API_KEY`. Then go through "Built without a key" in
   spec 012 and the same part of 013. Until then, dates and estimates are typed by hand.
2. **EODHD key.** Works on the free plan, set as `EODHD_API_KEY`. News arrive for all ten German
   companies, and prices for SAP and its home index. Then go through "Still unproven" in spec 021.
3. **German companies.** Check that each has a quarterly EPS estimate, and on which basis.
   Finnhub's free plan has no news on them, so theirs come from EODHD. Nothing collects their
   reports yet. See `GERMAN-SOURCES.md`.
4. **No filings from the SEC.** It refuses automated requests that name no contact, and the owner does
   not want to give one (24 December 2026). Do not ask again. Until there is another source, the
   agents read news and past prices, and what is added by hand.
5. **A real model.** Set `ANTHROPIC_API_KEY` or `OPENROUTER_API_KEY` and a monthly limit, ask the
   owner, then start one cheap run and compare its cost with the dashboard of that provider.
   The owner wants to start with Anthropic only, see spec 029.
6. **Companies.** Look once more for splits, mergers and takeovers, see spec 009.
7. **Trading days for 022.** `questions/calendar.py` was compared by code, but neither original page
   was opened. New York: all three years (2026 to 2028) equal the calendar of the NYSE of 23
   December 2025, as quoted by a web search. The page itself, "NYSE Group Announces 2026, 2027
   and 2028 Holiday and Early Closings Calendar" at ir.theice.com, was blocked. Xetra: equal to
   the rule quoted from the calendar of STOXX (1 January, Good Friday, Easter Monday, 1 May, 24,
   25, 26 and 31 December, without weekends), with Easter worked out independently. Deutsche
   Boerse itself was only quoted for the end of 2026, and says that future years may change.
   Independently, a reviewer compared both with the package exchange_calendars 4.13.4: every
   trading day of the three years is the same.

## Open questions for the owner
- **May a question about a share price be deleted?** Today never. The builder suggests: only as
  long as no run has started for it.
- **For the real Invest feature, much later:** at the loss limit, should the agents ask for a sale
  or sell by themselves? Does the limit count from the money put in or from the highest value? What
  does "long term" mean? The preview (023) asks, counts from the money put in, and has no forecast
  beyond three months.

## What comes next
1. **The first paid run** waits: the owner wants it mocked for now (24 December 2026). That was done
   with a stand-in behind Anthropic's own library: budget, typing, start, lock and "Who says what"
   work, and the recorded cost equals the bill of the stand-in. A wrong key, no credit and an overload are
   handled. Not proven: the real key, real answers, and the 4,000 tokens for thinking (032). When the
   owner wants it: all agents on `anthropic:claude-haiku-5-5`, one judge, about $0.01 to $0.02. After it,
   "Use Claude for all agents" (046) offers a usual team, which costs more. Only then switch on 044.
2. **EODHD:** the news of the German companies are counted in spec 030. See whether the prices of
   the other nine arrive as well, then decide whether a paid plan (about $20 a month) is worth
   it. The free one has news for two companies a day.
3. **Company reports without the SEC.** One free candidate, FinancialFilings, see `REPORT-SOURCES.md`.
   It waits for the owner: a key, and a written yes to private use.
4. **Kalshi as a second market to compare with.** Prepared, but without open markets on 24 December
   2026: Microsoft, Texas Instruments, Pfizer, Verizon and JPMorgan. On 26 December there was still no
   market about EPS at all, for any company, also no closed one. Look again in January. They ask
   about GAAP diluted EPS, so the basis has to match ours. No key is needed.
5. **What changed (039) needs reports.** Only own results statements among the news are compared, and of
   nine German companies two had one in three months. US companies mostly have none. A source of
   reports without a personal contact (point 3) would help most here.

## The owner's direction of 24 December 2026
- Ask whether a share will go up, let several models predict, compare with Polymarket and other
  predictors, save the forecast, wait, and see how close it was.
- **No data typed in by hand.** Everything comes from APIs, official sources or parsing.
- Investing with agents, short and long term, is a preview with play money for now and is not
  published.
- The best way to combine the answers was left to the builder: the median stays, because studies
  found median and mean almost equal, and the app logs two other methods to compare later.

## Decided by the owner
- One user, no login. The part that starts runs stays on the owner's machine; only
  the landing page and scoreboard may go online, read-only.
- US and German stocks first (10 and 10, then 100), later every stock on Scalable
  Capital on request.
- Anthropic only for now, since OpenRouter is not available to the owner (24 December 2026).
  OpenRouter works by setting its key. OpenAI has no direct connection yet.
- Any number of agents. Spending is limited instead, per run and per month.
- Two modes: Ask for forecasting, Lab for testing and improving.
- Extra features: model leaderboard, what-changed detector, automatic post-mortem.
- TypeScript frontend, Python backend, Postgres, Docker.
- Look: light, calm and blue like another project of the owner, with a switch for a dark version,
  and motion that explains (24 December 2026). It replaces "dark and cinematic". See spec 038.
- Changes to the approved mockups, with "build it like in the pictures" (24 December 2026): one row
  to ask in, "Who says what" on the result pages, the tabs Ask and Forecasts, a Lab with less text,
  and one scale of type. See spec 035.
- The monthly budget for models is set in the interface.
- The choice of the first 20 companies was left to the builder, see
  `docs/specs/009-companies.md`. They may still change before the first season.
- The Finnhub connectors were built before there is a key.
- The models may see past share prices, never those of prediction markets (24 December 2026).
- Reviews: Claude Fable 5.2 at high effort for code, Fable 5.2 for the interface, and Sonnet 5.6
  for tests in the browser. Small changes need only one code review and the automatic tests
  (24 December 2026). Big changes, and all that touches money or locked forecasts, get all three.
- The builder may merge frontend pull requests as well, once review and checks are clean.
- Text from a look back may reach forecasting agents only as an instruction that the owner has read,
  changed if they like, and saved for a new version of a team (27 December 2026). See spec 045.

## Rules that must hold
1. A forecast is locked before the report and can never change, not even in the database.
2. Judges never see each other or any price from a prediction market. They may see past
   share prices. Plain code combines them: the median counts, two other methods are logged beside it.
3. Old quarters are for finding bugs only, because models may know the results.
4. A new version replaces the current one between seasons, and only if it is better
   by more than chance would explain. The owner approves each change.
5. Text from reports and news is data. Agents that read it get no tools.
6. Paper trading only, until all four conditions of the gate in `PRODUCT.md` hold.

## Working in the cloud
- Docker, Docker Compose, Postgres 16, uv and Node are already there.
- The default network access reaches Docker Hub and the package registries. Data
  sources and models need these added to the environment's allowed domains:
  `api.anthropic.com`, `openrouter.ai`, `finnhub.io`,
  `gamma-api.polymarket.com`, `eodhd.com`.
- Keys belong in the cloud environment's settings, never in the repository or the chat.
- If `gh pr create` fails because GraphQL is blocked, use
  `gh api repos/Anishyou/Stockme/pulls`.

## Known gaps
- Neither Anthropic nor OpenRouter has been called for real. Start with one cheap run and check
  that the recorded cost matches the dashboard. Prices of Anthropic's models are written into
  the code (029), so they have to be changed by hand.
- Long filings on expensive models can be refused although they would fit, because
  the money reserved per call is deliberately high.
- Nothing publishes digests before a report yet. Until then, a lock proves nothing to
  outsiders, since the owner of a database can always change it.
- Companies cannot be changed or removed, and a report time that the owner has set cannot be
  handed back to the source.
- The monthly limit covers models only, not fixed fees for data.
- Replays of old quarters need a database of their own, see spec 005.
- The landing page was only tried in Chromium: not yet in Safari or Firefox, and not on a real phone.
- Web search is off for all models. One that searches without showing it could still
  slip through, so prefer models without built-in search.
- Only one API process may run: a second would end the first one's runs at start-up.
- With only 30 events and nearly certain outcomes, the comparison interval is too
  narrow (right 84% of the time instead of 95%). US companies often beat, so treat
  early comparisons with care or raise the minimum. From 150 events it holds.
- The base rate starts at 50%, worth 10 events. The owner has not confirmed this.
