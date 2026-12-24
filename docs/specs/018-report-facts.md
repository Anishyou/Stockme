# 018 Facts for the Report and Lab screens

**Goal:** the screens show what the backend decided and work out nothing themselves. The
rule for which forecast counts, and what the answer was, exists once: in `stockme/lab/`.

## Rules
- **Each forecast says how it was scored:** the answer and whether our call was right, or the
  one reason why it is not scored, with the same words as in the Lab (spec 005). A forecast of
  exactly 50% is no call. A correction changes this at once, as it does in the Lab.
- **Each forecast names its index** as a field of its own, so that nobody has to read the
  statement, which holds the salt.
- **Each run names its version** (lineup and prompt), also in the list of an event's runs. The
  list says which run counts for its version and when its forecasts were locked.
- **One event can be loaded alone,** and the list of events says for each where it stands, so
  that the page does not ask once per row.
- **A correction names the result that it corrects.** If another one is newer, it is refused
  with a 409. The same correction sent twice, or from two tabs, is so stored once.
- **The leaderboard gives the cost per judged event** of each model as a judge.
- No new number before the lock, and no market price where agents could see it.

## Done when
- Tests prove for every case of spec 005 that the forecast and the Lab say the same
- Tests prove that a correction sent twice, also at the same moment, is stored once
- Lint, strict types and all tests pass

## API
- `GET /api/runs/{id}`: `version`, `prompt_version`, and for each forecast `index_name` and
  `scoring` with `answer`, `call` and `not_scored_because`
- `GET /api/events/{id}/runs`: `version`, `prompt_version`, `locked_at`, `counts_for`
- `GET /api/events` and the new `GET /api/events/{id}`: `state`
- `POST /api/events/{id}/results`: `corrects`, together with `reason`
- `GET /api/lab/leaderboard`: `cost_per_event_usd`, `cost_unclear`

## Decided while building
- **Exactly 50% is exactly 0.5.** A median of 50.3% is a call, although a page that rounds
  shows 50%.
- **A run counts per question.** Without an estimate a run only answers the question about the
  index, so a later run can be the first for the other one. `counts_for` therefore lists
  questions. It also names a first forecast that cannot be scored, because none replaces it.
- **Where an event stands** is one of six words. Before the report time the runs decide:
  `no_forecast`, `running`, `locked`. A locked forecast stays `locked` while another run is on,
  and a failed run leaves none. After it the results decide: `result_missing`,
  `result_incomplete` (one question of two), `result_recorded`. The database's clock says which.
- **A correction gives the number** of what it corrects, as the history shows it. The database
  numbers results while it holds the event, so the number that a new row gets says for sure
  what it follows. If that is something else, the row is taken back before anybody sees it. So
  this needed no migration. Raw SQL can still correct without saying what.
- **Cost per judged event** covers what `forecasts` on the leaderboard counts: for each event
  the calls of the one judge whose answer counts, in that run, with its retries. One call
  answers both questions, so the cost is not split. Repeated and failed runs are not in it. An
  answer with a call of unclear cost is left out of the mean and counted in `cost_unclear`,
  since one timeout would otherwise blank the number for good. The scoreboard, which is about
  all money spent, counts such calls with everything reserved.
- **The page of a run** reads all forecasts and results of its event, in two more queries, and
  only once it has a forecast itself.
