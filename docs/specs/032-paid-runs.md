# 032 Before the first paid runs

**Goal:** no money for a run that cannot count or cannot finish, and no wrong count without
anybody seeing it. Five weaknesses that a review found just before the first real models.

## Rules
1. **A repeat is said before it is paid.** Only the first forecast that a version locks for a
   report or price question counts (005). So the server says before a start what a run would be:

   | `counting.word` | When | A paid run |
   |---|---|---|
   | `first` | this version has nothing locked and nothing open there | starts. One line says that this is the one that counts |
   | `partly` | it has locked one of the two questions about a report | starts, and only the other question counts |
   | `running` | another run of it is open there | needs a confirmation |
   | `already_locked` | everything that would be asked is locked | needs a confirmation |

   The start asks the same again, in turn with all other paid starts, and refuses such a run
   with 409 unless the request has `confirm_unscored`. So a second tab cannot slip past. Free
   runs only get the note, and nothing at all for `first`.
2. **A paid run whose usual cost is above its budget does not start**, in the check
   (`over_run_budget`) and at the start itself, for reports and price questions alike.
3. **Models that think are priced with 4,000 output tokens** for each answer, others with 1,500.
   The provider says it (`thinking_output_tokens` in `providers/base.py`), and the assumptions
   say that thinking is paid like the answer.
4. **An earlier report time of the calendar source is shown** on the page of the report, with
   both times. Forecasts that locked after the source's time and before ours are left out of the
   score (`time_disputed`) until the owner either corrects the time or keeps ours. Nothing moves
   by itself.
5. **Nothing is saved before a start.** The estimate for a price question takes the agents in the
   request, like the chat. Saving the same agents again gives the lineup that is there.

Locked forecasts, runs and lineups stay as they are. All of this is worked out when it is asked
for, except the owner's decision in 4.

## Done when
- Tests prove the rules above, also for two starts at once and for two savings at once
- Lint, strict types and all tests pass

## Decided while building
- **Failed and stopped runs do not matter,** since they locked nothing. A forecast that locked
  late does: it is still the first.
- **`needed` stays a warning.** A run sets aside the highest price of a call before it makes it.
  If the budget is enough for the usual cost but maybe not for that, the run may still finish.
- **A model that can never be used** is refused at the start as well. Otherwise the agents before
  it would be paid.
- **If a price is not known at the moment,** a start is not refused. The calls themselves
  need the price, so nothing is spent without one.
- **4,000 is not measured.** It is half of the most that one answer may have. No real call has
  been made yet. The first runs will tell, see the gaps.
- **When the source contradicts us:** its newest line about this period names a day and maybe a
  part of it, such as after the close. Only if all of that lies before our time, and not more
  than 21 days, it is another time. A bare day never contradicts a time on that day. If the
  source already had the reported EPS, the report was out by then, whatever hour it names.
- **The decision needs a place,** so there is one new column, `refused_source_time` of an event
  (migration 0010). It holds the time that the owner has refused. If the source later names yet
  another one, the question is open again.
- **The same agents** means the same roles and models in the same order, as the page compared
  them before. The newest such lineup is taken, with the name that it has. `POST /api/lineups`
  answers 200 for it, and 201 for a new one.

## API
- `counting` in the answers of `POST /api/chat` and of the estimate for a price question: `word`,
  `text` for people and `needs_confirmation`. Null if there is nothing to say.
- `confirm_unscored` in the request of a run
- `POST /api/price-questions/{id}/estimate` with `agents`, in place of `GET` with a lineup
- `earlier_report` in `GET /api/events/{id}`, and `refused_source_time` in `PATCH`

## Known gaps
- **The usual output is not learned from runs.** Calls keep their cost and not their tokens, so
  thinking cannot be told from a long prompt. Until tokens are stored, compare the cost of the
  first runs with the estimate by hand.
- OpenRouter has models that think as well. They are still priced with 1,500 tokens.
- If the source has renamed the quarter of a report, its earlier time is not seen.
- The owner can decide about the time after the result is known. The page cannot prevent that.
- A run can still start while the source already names an earlier time that has passed, as long as
  it has no reported EPS. Its forecast then waits for the decision.
- Lineups that were saved twice before this stay two versions in the Lab.
