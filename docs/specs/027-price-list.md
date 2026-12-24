# 027 Facts for the price screens

**Goal:** the screens of spec 025 can say before anything is stored what a question will be, why it
cannot be asked, and in the list what became of it. Backend only. Earnings stay as they are.

## Preview
`GET /api/companies/{id}/price-questions/preview` with `horizon` or `day`, and `level` if it is not the
last close. It answers the last close and its day, the level, the day, the deadline, the end and the
horizon, or the refusal. Nothing is stored.
- The preview and the asking both go through `work_out()` in `questions/asking.py`. It returns the
  question that would be stored, and the asking only stores it.
- `POST .../price-questions` takes the whole answer of the preview back as `seen`. If the question
  would now differ in anything, it is refused with `terms_changed`, and nothing is stored. The day of
  the last close alone would not be enough: a close can be corrected on the same day, and then the
  level is another one.
- `seen` is optional. Without it, the question is stored as it comes out.

## Fixed words for refusals
Every refusal of asking has a `code` beside the sentence, which stays in `detail`:

| Code | Status | Meaning |
|---|---|---|
| `no_company` | 404 | |
| `no_source` | 409 | nothing collects daily prices |
| `no_close` | 409 | no close of this company is stored |
| `close_too_old` | 409 | not from one of the last two trading days |
| `other_currency` | 409 | the close is not in the money of the exchange |
| `asked_already` | 409 | with the number of that question in `question_id` |
| `terms_changed` | 409 | since the preview |
| `deadline_passed` | 409 | while it was being stored |
| `outside_calendar` | 422 | trading days are not known that far ahead |
| `no_trading_day` | 422 | a weekend, a holiday or a day that has passed |
| `too_near`, `too_far` | 422 | not 3 to 70 trading days ahead |
| `level_too_far` | 422 | more than ten times above or below the last close |

- `close_too_old`, `other_currency` and `level_too_far` also bring the last close, its day and its
  currency.
- A request in a wrong form (such as both a horizon and a day) is no refusal of this kind. It is
  answered with a list in `detail` and without a `code`, as everywhere.
- The questions of Polymarket carry the same words in `code`, beside `reason`.

## The list
`GET /api/price-questions` and `GET /api/price-questions/{id}` also have:
- `result`: the newest close, what one share has become by splits, and the answer yes or no.
- `forecast`: the chance, when it locked, its version and run, whether it was made up by fake agents,
  and whether it was right once that is known.

Both follow the rules of the Lab, with its own code. A list of any length takes four queries.

**With several versions, the first to lock is shown,** and `versions` says how many there are.
- Which one is first is settled before anybody knows the result. The best, the newest or the average
  of all would let later runs change what the list says about an old question. A reader would then
  see more hits than there were.
- For the same reason, only the first forecast of each version counts, and none that locked late.
- A version with a fake agent is only shown if there is no other, and `made_up` says so. This is
  decided by who answered, not by what was said. The page of a report does the same.
- One model alone (034) is only shown if no team of agents has locked, and `one_model` names it. This
  too is decided by who answered.
- The list is no measure of skill. That is the Lab.

No price of Polymarket is in the list, not even after the lock. It stays with the run.

## Locked during trading
A forecast of a price question has `locked_during_trading`, by the opening hours that the Lab uses to
leave out its price-only forecast. Forecasts about a report do not have the field.

## Done when
- A test compares the preview with the stored question, and each refusal in both places
- Tests prove: nothing is stored by a preview or a refusal, a corrected close is noticed, two people
  asking at once get one question, later versions do not change the list, and the number of queries
  stays the same
- Lint, strict types and all tests pass

## Known gaps
- On a day with half a session, trading counts as going on until the usual close, as in the Lab.
- If the first real forecast locks after one of fake agents, the list changes from the one to the
  other. The same happens if the first team locks after one model alone (034).
