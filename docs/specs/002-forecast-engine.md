# 002 Forecast engine

**Goal:** a lineup of agents researches one earnings event and leaves a forecast
that the service never changes and that Postgres refuses to change by ordinary SQL.
Whoever controls the database can get around that. The proof against them is the
forecast's digest, published before the report.

## Lineups
- A lineup has any number of agents. Roles: `filings`, `news`, `numbers`, `bull`,
  `bear`, `judge`. Each agent names its own model. At least one judge is needed;
  every other role is optional, so a single judge is the single-agent control.
- There is no limit on agents. Spending is limited instead.
- Saved lineups never change. An edit makes a new one.

## Models
- A model is written `provider:model`, such as `openrouter:vendor/model` or
  `fake:steady`. Version 1 has `openrouter`, `fake` and `anthropic` (029). Adding a provider must
  need one new class and its key, nothing else.
- OpenRouter: OpenAI-compatible chat completions, JSON schema output, and the
  real cost from `usage.cost`. Its key is `OPENROUTER_API_KEY`.
- The fake provider is deterministic, free and used in every test.

## A run
1. Documents come with the request for now (title, URL, published time, text).
   One dated after the run's start is refused: agents must not see the future.
2. Analysts work in parallel, then bull and bear, then the judges. Calls run at
   most `MAX_PARALLEL_CALLS` at a time, so large lineups are slower, not broken.
3. Every claim names the document it came from. Claims naming an unknown document
   are dropped and counted.
4. Judges never see each other. Each answers two questions, and for each gives
   both the chance of "yes" and the chance of "no", because models lean towards
   yes. The two are reconciled as `(yes + 1 - no) / 2`:
   - `eps_beat`: will reported EPS be above the estimate? (only with an estimate)
   - `beats_index`: will the stock beat its home index in the first session?
5. Plain code combines them: the median counts; the geometric mean of odds and
   the simple mean are stored beside it. Single answers are held to 1%-99%.
6. An answer that is not valid is asked for once more, then the run fails.

## Budget
- `RUN_BUDGET_USD` (default 2.00) caps a run; a request may lower it, never raise it.
- Money is reserved before each call, so parallel calls cannot overshoot together.
- A run that hits its budget stops with no forecast. A partial panel is not the
  lineup that was asked for.

## The lock
- A forecast stores the estimate, basis, currency and report time as they stood.
- It can only be written before `report_at`, by the database's own clock.
- Triggers in Postgres refuse UPDATE, DELETE and TRUNCATE on forecasts and votes.
- Each forecast has a SHA-256 digest of its canonical JSON with a random salt, so
  the digest can be published before the report and proven afterwards.
- Every agent call is stored: role, model, prompt version, output, cost, time.

## API
- `POST /api/lineups`, `GET /api/lineups`
- `POST /api/events/{id}/runs` answers 202 at once; the run continues in the background
- `GET /api/runs/{id}`: status, spend, one entry per agent with its state, claims,
  and the forecasts. The interface polls this to draw the live flow.
- `POST /api/runs/{id}/cancel`
- Runs left open by a restart are marked as failed on start-up.

## Safety
- Documents are untrusted. They are fenced and labelled as data in prompts, and
  agents have no tools. API keys never appear in logs, errors or responses.

## Done when
- A run with the fake provider goes from request to locked forecast in tests
- Tests prove: the lock holds against raw SQL, late runs leave no forecast, the
  budget holds with many parallel judges, cancel works, bad answers are retried once
- Lint, strict types and all tests pass

## Decided while building
- **The event changes during a run.** The forecast keeps the estimate the agents
  were shown when the run started, and the report time as it stands at the lock.
  If that time has passed by then, there is no forecast.
- **The event changes after a lock.** The forecast stays as it is, so an outcome is
  scored against the estimate in the forecast, never the one in the event. If the
  report time is corrected to before the lock, `locked_in_time` turns false and the
  forecast must not be scored.
- **What stays once agents have worked on an event:** its company and period, and
  everything a run was asked to do. Runs, their documents, agents and calls cannot
  be deleted. Once its report time has passed, the event cannot move into the future
  again, because its result may be known.
- **Companies may change** their name, ticker and country. The statement of each
  forecast holds the ones it was made for, with the index to beat, so score against
  those.
- **Who reads what.** Analysts read the documents. The others read the analysts'
  claims, or the documents if there are no claims. Judges also read bull and bear.
- **Unclear cost counts in full.** A call that timed out, broke off or was cancelled
  counts with all the money reserved for it, and is marked `cost_known = false`.
- **Reservations are true upper limits:** one token per byte of prompt plus the full
  output, at the model's highest listed price, which is also sent as the price cap.
  Long documents for an expensive model can therefore be refused although the real
  cost would fit. Calls wait while others may still give money back.
- **A call that costs more than was reserved** ends the run without a forecast once
  the budget is exceeded.
- **No web search.** It is switched off in every request, since agents may only read
  the documents of their run. Models that always search are refused: those that list
  a price for web search and also take `web_search_options`. The price alone says
  nothing, because current models of Anthropic, OpenAI and Google list one too. A
  model that searches without either sign can slip through. Its answer is thrown away
  if it shows a search, but one that hides it would count.
- **The digest** covers `statement`, the exact text that the API returns. It holds
  the lineup, the votes and the salt, so it stays private until the report.
- **What the triggers stop:** every ordinary change, also in a session that switches
  ordinary triggers off (replica mode), and a transaction that waits past the report
  before it commits.
- **What they do not stop:** somebody with raw SQL access can ask for the deadline
  check early (`SET CONSTRAINTS ALL IMMEDIATE`) and commit after the report. The
  owner of the tables can drop a trigger or rewrite a column with `ALTER TABLE`. A
  rewritten column no longer fits the statement, which still holds the original. A
  forecast is proven only if its digest was published before the report.
- **The database goes away.** A run that loses it fails, and is marked so when the
  database is back, or at the next start.
- **One process** runs the API. A second one would end the first one's runs at start.
