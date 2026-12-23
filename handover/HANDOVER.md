# Handover, 23 December 2026

Everything a new session needs to continue. Update this file when a milestone ends.

## State

| Part | State |
|---|---|
| 001 Foundation | Merged. API, Postgres, Docker, checks on every pull request |
| 002 Forecast engine | Merged after review, 215 tests |
| 003 Scoring maths | Merged after review, 132 tests. Not connected to the API yet |
| Mockups, 5 screens | In `docs/design/m1/`. Approved on 23 December 2026, for now |
| Frontend | Being built, Run first |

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
  `gamma-api.polymarket.com`.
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
- One lineup can run more than once on an event. The Lab must decide, before any
  result is known, which run counts. Suggested: the first one that locks.
- Scoring must skip forecasts with `locked_in_time: false` and use the estimate stored
  in the forecast.
- There is no endpoint that lists the runs of an event. The frontend will need one.
- Web search is off for all models. One that searches without showing it could still
  slip through, so prefer models without built-in search.
- Only one API process may run: a second would end the first one's runs at start-up.
- With only 30 events and nearly certain outcomes, the comparison interval is too
  narrow (right 84% of the time instead of 95%). US companies often beat, so treat
  early comparisons with care or raise the minimum. From 150 events it holds.
- The base rate starts at 50%, worth 10 events. The owner has not confirmed this.
