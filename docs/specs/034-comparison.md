# 034 Our agents, Polymarket and one model alone

**Goal:** for each question the owner sees who said what, and after the result who was closer. Over
many results the Lab says whether the agents are better than the others. Backend only: the pages of
the approved pictures are built on it.

## Rules
- **Three voices for one question:** our agents (the median that counts), Polymarket's price as it
  was saved right after that lock, and one model alone. In the Lab the base rate is the fourth.
- **One model alone** is a run of a lineup that has a single judge and nobody else. It costs money, so
  it never starts by itself. The answer says whether there is one, who gave it, and whether it can
  still be asked.
- **Always the same events for both.** Whatever only one of two has answered is left out and counted,
  with the reason.
- The maths is that of 003: Brier score, clusters, intervals, and no interval with too few results.
  The error of a market price is the Brier score of the price as a chance.
- No agent sees any of it, and nothing that is locked or saved changes. No migration.

## Which forecast counts
Fixed here, before any result is known. Only who locked, when, and what was asked can decide. What a
forecast says, and how it turned out, cannot.
1. Of each version only its first forecast, and none that locked late (005).
2. If any real one has locked, those with a fake agent are ignored.
3. **Our agents:** the first to lock of all lineups with more than one agent.
4. **One model alone:** the first to lock that was asked exactly the same as the agents, meaning the
   same estimate, basis and currency, or the same index. A second model that is asked later changes
   nothing on the page. In the Lab each of them has its own line, so nobody has to choose.

The list of price questions (027) now follows the same rule: one model alone is only shown as the
forecast of a question if no team has locked. Otherwise the large number of a page and the line "Our
agents" could differ.

## What does not count
It is shown, but takes no part in who was closer, and is not scored beside the agents in the Lab.
- **A price with little trading.** 014 set the limits and says that such a price means little: its
  middle can lie between 7 and 67 cents. Such a middle often scores badly, so to count it could make
  our agents look better than they are. The limits were set before any result, and
  `markets/prices.py` stays the only place for them. The Lab says how many were left out as `thin`.
- **One model that locked at another stage of trading.** If the exchange opened or closed between the
  two locks, one of them could know more (022). The offer to ask one model says so beforehand.

Polymarket needs no such rule: its price is fetched within minutes of the lock, so both could know
the same, also during trading.

## One model alone reads everything
It gets the documents themselves, in full, because no analyst has condensed them. That was so since
002, and a test now holds it. So no prompt and no version had to change, and normal lineups get what
they got. With 033 it also reads how the share moved, since that is one more document of the run.

## API
- `GET /api/price-questions/{id}/who-says-what`: one answer
- `GET /api/events/{id}/who-says-what`: a list, one for `eps_beat` and one for `beats_index`
  - `agents`, `polymarket` and `one_model` each have `chance`, `counts`, `note` (why there is no chance
    or why it does not count) and, after the result, `off_by`: the points of 100 between it and the
    answer.
  - `polymarket.market` is the saved price as in the answer for a run, with `thin`.
  - `one_model.status` is `locked`, `running`, `other_question` or `none`, with `model` and `can_ask`.
  - `answer`, `closest` (several if equally close) and `text`, the sentence for the page.
- `GET /api/lab/beside?question=&horizon=&level=&version=`: this version beside the base rate,
  Polymarket and each version that is one model alone. For each: `mean_errors` of both,
  `comparison`, `further_results` and `left_out` with the number and the reason.
- `one_model` names the model in every version of the Lab, and in the forecast of the list of price
  questions. It is null for a team.

## Decided while building
- **Whole points.** `off_by`, `closest` and the sentence use the whole percent that a page shows. Two
  that both read 62% are equally close, although one of them was 62.3%. The Lab uses the exact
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
  leads to the market prices or to the Lab.

## Done when
- Tests go from a question to three voices, a result and who was closer, for prices and reports
- Tests prove: the choice does not depend on what was said or on the result, each pair is scored on
  shared events only, thin prices are counted as left out, and nothing reaches an agent
- Lint, strict types and all tests pass

## Known gaps
- **Polymarket will be missing most of the time.** It has no German companies, and of our US companies
  only Microsoft has had questions about closes (022). Its markets about earnings open 6 to 13 days
  before the report (014). So its line in the Lab is about few and special events.
- For reports, a model that is asked days after the agents may know more news. The Lab has no rule
  against that, for any two versions. Asking right after the agents avoids it.
- If the first model alone was asked about another estimate, `can_ask` stays false, although a second
  model could still answer the right one. Asking it works.
- One model alone does not say whether agents help or a better model does. That needs a model that
  also sits in the team.
