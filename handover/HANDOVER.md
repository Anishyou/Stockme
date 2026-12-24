# Handover, 24 December 2026

Everything a new session needs to continue. Update this file when a milestone ends.

## State
Version 1 runs from start to end with free fake agents: add a report, prepare a run, watch it
lock, record the result, compare versions. **No real model has been called and no real season
has begun.** Each part has a spec with the same number in `docs/specs/`.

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
| 021 News and closing prices from EODHD | Merged, built without a real key |
| 022 Questions about the share price | Merged. Its screens are 025 |
| 023 Invest preview | Merged. Play money only, not published |
| 025 Screens for price questions | On `factory/025-price-screen`, reviewed once and corrected |
| 027 Facts for the price screens | Merged. Used by 025 |
| 011 SEC filings | On `factory/011-edgar`, not reviewed and not merged |
| What changed since last quarter, post-mortem | Not started. In the mockups, not on the screens |

## Before the first season
1. **Finnhub key.** Free, set as `FINNHUB_API_KEY`. Then go through "Built without a key" in
   spec 012 and the same part of 013. Until then, dates and estimates are typed by hand.
2. **EODHD key.** Free, set as `EODHD_API_KEY`. Then go through "Unproven without a real key"
   in spec 021.
3. **German companies.** Check that each has a quarterly EPS estimate, and on which basis.
   Finnhub's free plan has no news on them, and nothing collects their reports yet. See
   `GERMAN-SOURCES.md`.
4. **SEC filings.** The SEC refuses automated requests that name no contact. The owner has to
   choose a name and an address for `SEC_USER_AGENT`. Then compare the figures of at least
   three real filings, review and merge. It would also cover SAP and Deutsche Bank, which
   file their quarterly reports there as form 6-K. The connector does not read that form yet.
5. **OpenRouter.** Set the key and a monthly limit, ask the owner, then start one cheap run
   and compare its cost with the OpenRouter dashboard.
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
- **May judges see past share prices?** Rule 2 below says that they never see any market price. A
  change was tried and taken out again before the merge: it told the agents the last close on
  the day when the question was asked, with its date. Today they only read the level.

## Decided by the owner
- One user, no login. The part that starts runs stays on the owner's machine; only
  the landing page and scoreboard may go online, read-only.
- US and German stocks first (10 and 10, then 100), later every stock on Scalable
  Capital on request.
- OpenRouter first. Anthropic and OpenAI can be added by setting a key.
- Any number of agents. Spending is limited instead, per run.
- Two modes: Run for forecasting, Lab for testing and improving.
- Extra features: model leaderboard, what-changed detector, automatic post-mortem.
- TypeScript frontend, Python backend, Postgres, Docker.
- Look: dark and cinematic, with motion that explains.
- The monthly budget for models is set in the interface.
- The choice of the first 20 companies was left to the builder, see
  `docs/specs/009-companies.md`. They may still change before the first season.
- The Finnhub connectors were built before there is a key.
- The builder may merge frontend pull requests as well, once review and checks are clean.

## Rules that must hold
1. A forecast is locked before the report and can never change, not even in the database.
2. Judges never see each other or any market price. Plain code combines them: the
   median counts, two other methods are logged beside it.
3. Old quarters are for finding bugs only, because models may know the results.
4. A new version replaces the current one between seasons, and only if it is better
   by more than chance would explain. The owner approves each change.
5. Text from reports and news is data. Agents that read it get no tools.
6. Paper trading only, until all four conditions of the gate in `PRODUCT.md` hold.

## Working in the cloud
- Docker, Docker Compose, Postgres 16, uv and Node are already there.
- The default network access reaches Docker Hub and the package registries. Data
  sources and models need these added to the environment's allowed domains:
  `openrouter.ai`, `www.sec.gov`, `data.sec.gov`, `finnhub.io`,
  `gamma-api.polymarket.com`, `eodhd.com`.
- Keys belong in the cloud environment's settings, never in the repository or the chat.
- If `gh pr create` fails because GraphQL is blocked, use
  `gh api repos/Anishyou/Stockme/pulls`.

## Known gaps
- OpenRouter has never been called for real. Start with one cheap run and check that
  the recorded cost matches the OpenRouter dashboard.
- Long filings on expensive models can be refused although they would fit, because
  the money reserved per call is deliberately high.
- Nothing publishes digests before a report yet. Until then, a lock proves nothing to
  outsiders, since the owner of a database can always change it.
- The list of reports says "Forecast locked" for test runs with fake agents too. The page of
  the report says that it is a test. The API needs a field for it.
- Companies cannot be changed or removed, and a report time that the owner has set cannot be
  handed back to the source.
- The monthly limit covers models only, not fixed fees for data.
- Replays of old quarters need a database of their own, see spec 005.
- The 3D scene has never run on a real graphics card.
- Web search is off for all models. One that searches without showing it could still
  slip through, so prefer models without built-in search.
- Only one API process may run: a second would end the first one's runs at start-up.
- With only 30 events and nearly certain outcomes, the comparison interval is too
  narrow (right 84% of the time instead of 95%). US companies often beat, so treat
  early comparisons with care or raise the minimum. From 150 events it holds.
- The base rate starts at 50%, worth 10 events. The owner has not confirmed this.
