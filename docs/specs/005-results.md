# 005 Results and Lab API

**Goal:** record what really happened after a report, and let the Lab say how good
each version is. The maths exists in `stockme/evaluation/`; this connects it.

## Results
- One result per event and question, recorded only after `report_at` has passed by
  the database's clock.
  - `eps_beat`: the reported EPS with its basis and currency.
  - `beats_index`: the change of the share price and of the home index, both in
    percent, in the first session that could react to the report.
- Facts are stored, never a yes or no. The answer is worked out in code.
- Each result has a source address and the time it was recorded.
- Results are never edited or deleted, in the database as well. A correction is a new
  row with a reason; the newest row counts and the history stays visible.
- An event with a result cannot move into the future, even if no agent worked on it.

## Which answer counts
- `eps_beat` is judged against the estimate **in the forecast**, never the one in the
  event. Exactly the estimate is a no, as the judges were told. A result whose basis or
  currency differs from the forecast's cannot score it.
- `beats_index`: yes if the share did better than the index. Equal is a no.
- A forecast with `locked_in_time` false is never scored.

## Which forecast counts
- A **version** is a lineup together with the prompt version its run used.
- If a version ran more than once on an event, the first forecast to lock counts, for
  each question. This is fixed here, before any result is known.
- Whatever is left out is counted by reason and shown: not reported yet, result missing
  although the report is out, locked late, not the first run, basis or currency does not
  match.

## The Lab
All per question. Pure calculation runs outside the event loop.
- **Scoreboard:** each version with its mean Brier score for the median (the one that
  counts), the geometric mean of odds and the simple mean; number of events; model cost;
  the base rate's score on the same events and the comparison with it.
- **Compare** two versions, with the number of further results needed if undecided.
- **Calibration** of one version.
- **Leaderboard** of models as judges. The first counting forecast in which a model
  judged an event gives its answer; if it sat twice in that panel, the lower position
  counts. The request may name the models and may be held to one lineup, whose judges
  all read the same material.
- Two versions that were asked about different estimates for an event answered
  different questions. Such an event is left out of their comparison and counted,
  whatever the result was.
- The base rate learns from every event with a result. For an event that a version
  forecast, that version's estimate counts; for others, the estimate that the event had
  when its result was first recorded, which is stored with the result.
- Season and order use the event's report time as it stands now.

## Also
- `GET /api/events/{id}/runs` lists the runs of an event, newest first.

## Done when
- A test goes from fake run to locked forecast to result to scoreboard
- Tests prove: an estimate edited after the lock changes nothing; late, repeated and
  mismatched forecasts are left out and counted; results hold against raw SQL
- Empty data gives a clear, empty answer and never an error
- Lint, strict types and all tests pass

## API
- `POST /api/events/{id}/results`, `GET /api/events/{id}/results` (history, newest first)
- `GET /api/events/{id}/runs`
- `GET /api/lab/scoreboard`, `/compare`, `/calibration`, `/leaderboard`, each with
  `question`. A version is named `lineup:prompt`, such as `12:1`, as on the scoreboard.

## Decided while building
- **First or correction.** The first result has no reason, every later one needs one.
  The database numbers them while it holds the event, so of two people at once only one
  is first. The number, the time and the event's estimate are set by the database,
  whatever an insert says.
- **The index.** A `beats_index` result keeps the name of the home index at that moment.
  A forecast made for another index, as its statement says, is not scored. It is counted
  with the other results that do not match. A correction keeps the index of the result
  that it corrects, even if the company has moved since.
- **One reason each.** A forecast that is left out is counted under the first that fits:
  not the first run, locked late, not reported yet, result missing, does not match. So
  scored and left out add up to all forecasts. A growing number of missing results may
  mean that only welcome ones were recorded.
- **The first forecast is never replaced.** If it was late or does not match the result,
  a later run of that version does not step in.
- **What a judge's first counting forecast is.** The first one that is scored, over all
  versions that the model sat in.
- **The leaderboard and different estimates.** An event that all listed models judged, but
  about different estimates, is left out and counted, as in a comparison.
- **What the base rate learns from.** A version's own estimate counts only for events
  where its forecast is scored. An event without an estimate, or with a result on another
  basis, teaches nothing about `eps_beat`.
- **Model cost** is that of all runs of a version, also failed and repeated ones, and for
  both questions together, because the calls answer both.
- **The prompt version is kept with the run**, whose terms the database protects. The
  calls also name it, but rows can be added to them, so they do not decide anything.
  Runs from before migration 0003 took it from their calls. Those that never called a
  model have none and belong to no version.
- **Not a number.** Postgres can store NaN in numeric columns. Results refuse it, since
  nothing can be compared with it and a result can never be removed.
- **Further results.** With a measured spread it is the estimate of `results_needed` for
  the difference seen so far. Before that only the least that is needed is given, and the
  note says so.
- **The scoreboard is not a ranking**, because versions are scored on different events.
  It lists the newest version first.
- **The country** of a season is the company's current one.

## Known gaps
- After a result, the report time can still be corrected within the past. That can move
  a forecast between scored and locked late, and nothing records the change.
- The report time is taken as entered. A run on an old quarter with an invented report
  time in the future would be scored like a real one, although the model may know the
  result. So replays and debugging use a separate database, never the real one.
