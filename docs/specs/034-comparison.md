# 034 Our agents, Polymarket and one model alone

**Goal:** for each question the owner sees who said what, and after the result who was closer. Over
many results the Lab says whether the agents are better than the others. Backend only: the pages of
the approved pictures are built on it.

## Rules
- **Three voices for one question:** our agents (the median that counts), Polymarket's price as it
  was saved right after that lock, and one model alone. In the Lab the base rate is the fourth.
- **One model alone** is a run of a lineup that has a single judge and nobody else. With an instruction
  of the owner (045) it is a team and not this. It costs money, so it never starts by itself, unless the
  owner switches that on (044). The answer says whether there is one, who gave it, and whether it can
  still be asked.
- **Always the same events for both.** An event that the version has answered and the other one has
  not is left out and counted, with the reason. An event that only the other one has answered plays no
  part in that line, and is not counted there.
- **Always the same documents for both.** Our agents and one model alone count against each other only
  if both runs read the same, on a page and in both comparisons of the Lab.
- **Nobody can pick an opponent whose answer they have seen.** Once the number of the agents is
  known, there is one try only for the place of one model alone, and only a model that has not answered
  the question alone before can count there. What somebody expects of a model is another matter, see
  the known gaps.
- The maths is that of 003: Brier score, clusters, intervals, and no interval with too few results.
  The error of a market price is the Brier score of the price as a chance.
- No agent sees any of it, and nothing that is locked or saved changes. No migration.

## Which forecast counts
Fixed here, before any result is known. Only who locked, when, what was asked and what was read can
decide. What a forecast says, and how it turned out, cannot.
1. Of each version only its first forecast, and none that locked late (005).
2. If any real one has locked in time, those with a fake agent are ignored. A real one that locked late
   does not hide them.
3. **Our agents:** the first to lock of all lineups with more than one agent.
4. **One model alone** has one place on the page:
   - It goes to the first model alone that locked, if that one can be compared with the agents (see
     below), whether it was before or after them.
   - If it locked before the agents and cannot be compared, the place goes to the first model alone that
     locks after them, whether that one can be compared or not. Until then the early one is shown and
     does not count.
   - Whoever has the place after the agents keeps it for good, also without counting. Otherwise one
     could ask several with other documents, look at their numbers, and then ask the one again that
     looks worst beside the agents.
   - A model that has answered this alone before, in whatever lineup and with whatever prompts, and
     answers again after the agents takes the place too, but does not count. Only its first answer
     can. Otherwise one could ask several before the agents and then ask the worst one again. If it were
     passed over, one could look at any number of repeated answers first. `answered` names these models,
     so that a page can offer another one or warn.
   - The Lab follows with the reason `answered_before`: a further answer of the same model alone is not
     compared with a team there either, in `/api/lab/beside` and in `/api/lab/compare`.
   - `others` says how many other models alone have locked, so that a page can say so. In the Lab each
     of them has its own line.

The list of price questions (027) and the pages of a question and of a report follow the same rule:
one model alone is only their forecast if no team has locked. Otherwise the large number and the line
"Our agents" could differ. The pages load the runs themselves, so `choose` in
`frontend/src/reports/versions.ts` repeats the rule, with a test.

## What does not count
It is shown, but takes no part in who was closer, and is not scored beside the agents in the Lab.
- **A price with little trading.** 014 set the limits and says that such a price means little: its
  middle can lie between 7 and 67 cents. Such a middle often scores badly, so to count it could make
  our agents look better than they are. The limits were set before any result, and
  `markets/prices.py` stays the only place for them. The Lab says how many were left out as `thin`.
- **One model that locked at another stage of trading.** If the exchange opened or closed between the
  two locks, one of them could know more (022). The offer to ask one model says so beforehand.
- **One model that read other documents than the agents,** whoever was first, for reports and price
  questions alike. Somebody who reads the guidance of yesterday beats somebody who was asked three
  weeks before, and that is no skill. If it were counted, it would mostly flatter our agents, and the
  decision in PRODUCT.md rests on this number.
  - Compared is what a prompt shows of each document: title, address, day and the whole text. The
    past share prices of 033 are one of the documents. Their order does not matter.
  - It comes from `run_documents`, which are kept with each run and never change. The texts are long,
    so only the runs of pairs for which nothing else has decided are looked at.
  - The Lab counts these as `different_documents`. If the exchange has also opened or closed in
    between, only `different_sessions` is named, as on the page.

- **A forecast that locked after an earlier report time that the source names** (032), of the agents or
  of one model alone. It may have known the result, so it waits for the owner. It keeps its place all the
  same, because the owner may have seen the numbers by then, and a decision must not choose who is
  compared. If it is that of the agents, nothing beside it counts either, and nobody is called closer.
  The Lab does not score it at all, so beside a version it reads as `no_forecast`.

**When one model gets the same documents.** Always, if it is asked from the page: the start of a run
takes `documents_of_run`, the number of a run about the same report or question that has locked. The new
run gets a copy of what that one has read, with the past share prices in it, and nothing else. So the
rule above holds by itself. Nobody gets anything newer this way, because all of it is older than that
lock. The other rules stay: the bell, and a model that has answered before.

A run that is started without it reads what is stored then. It gets other documents if, since the *start*
of the run of the agents,
- a source was collected (every day by itself, or by hand) and found something new or an edit,
- a session has ended and its close is stored, or an older close was corrected,
- a stored document has become current, because it is dated later than the start of the first run,
- the oldest document fell out of the time window of 120 days, or another report of the company came out,
- or one of the two requests names its documents itself, and the other does not name the same.

Polymarket needs no such rule: its price is fetched within minutes of the lock, so both could know
the same, also during trading.

## One model alone reads everything
It gets the documents themselves, in full, because no analyst has condensed them. That was so since
002, and a test now holds it. So no prompt and no version had to change, and normal lineups get what
they got. With 033 it also reads how the share moved, since that is one more document of the run.

## API
- `GET /api/price-questions/{id}/who-says-what`: one answer
- `GET /api/events/{id}/who-says-what`: a list, one for `eps_beat` and one for `beats_index`. Without an
  estimate there is only the one for `beats_index`, unless `eps_beat` was forecast before
  - `agents`, `polymarket` and `one_model` each have `chance`, `counts`, `note` (why there is no chance
    or why it does not count) and, after the result, `off_by`: the points of 100 between it and the
    answer.
  - `polymarket.market` is the saved price as in the answer for a run, with `thin`.
  - `one_model.status` is `locked`, `running`, `other_question` or `none`, with `model`, `others`,
    `answered` and `can_ask`: whether the answer of a further model would take the place. That can be so with every
    status but `running`.
  - `one_model.would_count`: whether that answer could count, if the model has not answered this before
    and reads the same. False once the exchange has opened or closed since the agents locked, so that a
    page can say so before money is spent.
  - A model alone that locked too late is named in the `note`, so that nobody thinks that none was asked.
  - `answer`, `closest` (several if equally close) and `text`, the sentence for the page.
- `POST /api/events/{id}/runs`, `POST /api/price-questions/{id}/runs`, the estimate of a price run and
  `POST /api/chat` take `documents_of_run` in place of `documents`. Both together are refused with 422, a run
  about something else or without a lock with 409.
- `GET /api/lab/beside?question=&horizon=&level=&version=`: this version beside the base rate,
  Polymarket and each version that is one model alone. For each: `mean_errors` of both,
  `comparison`, `further_results` and `left_out` with the number and the reason.
- `GET /api/lab/compare` has `different_documents` and `answered_before` between a team and one model
  alone: the events left out for these reasons.
- `one_model` names the model in every version of the Lab, and in the forecast of the list of price
  questions. It is null for a team.

## Decided while building
- **The percent of the page.** `off_by`, `closest` and the sentence use what a page shows, which is
  whole percent. Two that both read 62% are equally close, although one of them was 62.3%. Near 50% a
  page shows more digits, such as 49.6% and 50.4%, because these are two answers. So the sentence says
  "0.8 points" there, `off_by` is 50.4 and 49.6, and nobody calls them equal. The Lab uses the exact
  numbers.
- **"More confident"** is only said if both are at 50% or above. Below that, a lower chance is more
  confidence in a no, so the sentence says "put the chance 15 points lower".
- **The sentence is about Polymarket** if its price counts, else about one model alone.
- **Own error in each line.** The version's error stands beside each of the others, and it differs from
  line to line, because the shared events differ. The mockup has one scale for all five rows. That
  would only be fair if all five had answered the same events, so a page should draw the difference
  to the version, or both errors of one line, and never compare two lines with each other.
- **Each comparison has its own 95%.** With many models alone, one in 20 looks different by luck.
- **Fake models** only stand beside versions with fake agents.
- **`beats_index`** has no market at all. The Lab counts this as `never_asked_there`.
- **A test follows the imports** of everything that builds prompts or collects documents. None of it
  leads to the market prices or to the Lab. The chat takes the shape of a lineup from
  `api/schemas.py`, where the shapes of all answers are. The test allows those three names only, and
  no other way.

## Done when
- Tests go from a question to three voices, a result and who was closer, for prices and reports
- Tests prove: the choice does not depend on what was said or on the result, each pair is scored on
  shared events only, thin prices are counted as left out, and nothing reaches an agent
- Lint, strict types and all tests pass

## Known gaps
- **Polymarket will be missing most of the time.** It has no German companies, and of our US companies
  only Microsoft has had questions about closes (022). Its markets about earnings open 6 to 13 days
  before the report (014). So its line in the Lab is about few and special events.
- **Two teams, or two models alone, are still compared in the Lab (`/api/lab/compare`) if they read
  different documents.** Only events with different estimates or with a bell in between are left out
  there. So of two teams, the one that was asked later can look better only for that reason. A team
  against one model alone follows the rule above, and so does a new version of a team against the team
  that it was made from (045).
- One try after the agents also means that a mistake costs the place: a model that is asked too late,
  or one that has answered this alone before, is shown there for good and does not count. The Lab still
  counts every other one that read the same.
- **A model is known by its name.** A nearly identical one under another name counts as a new one: a
  newer edition, a free variant, or the same one from another provider. Its answer can be guessed
  from the one that was seen before the agents.
- If the estimate or the index has changed since the agents locked, `can_ask` is false. One that is
  asked by hand all the same takes the place, with the status `other_question`.
- The place is taken when an answer locks. Somebody who starts several runs at once cannot know which
  one is first, but gets the first.
- A run that is started by hand through the API, without `documents_of_run`, can still read something
  else than the agents and then does not count. The page sends it for every draft of one model alone,
  unless documents were added by hand, and then it says that the answer will not count.
- **One model alone can be asked about a report weeks after the agents, and still counts.** Its answer
  cannot know anything newer, because it reads the same documents. But whether somebody asks at all, and
  which model, can depend on news that they have seen since. For a share the bell keeps that short.
- The same documents do not mean the same prompts. After a new prompt version, a model on the new one
  still counts against agents on the old one.
- The page of a report shows one version for both questions, and the comparison chooses for each
  question. They differ if the first team had no estimate to forecast yet and got one later.
- One model alone does not say whether agents help or a better model does. That needs a model that
  also sits in the team.
