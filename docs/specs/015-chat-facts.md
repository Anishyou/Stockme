# 015 What the chat knows, as data

**Goal:** the interface shows what a draft would read, why it cannot start and what a
message has changed, without searching for it in sentences.

## Rules
- `POST /api/chat` also answers with:
  - `changed`: the part of the reply that is about this message, such as what it changed or
    why it was not understood. Cost, warnings, documents and the way on are not in it.
  - `reading`: how many stored documents a run would read now, how many would be left out,
    and since when they count. Null if the request has its own documents or there is no
    company yet.
  - `blocked_by`: a fixed word for the reason in `reason`, such as `no_budget` or `reported`.
    Null if the draft can start.
- All other fields stay as they are.
- Dropped, see below: `GET /api/runs/{id}` also names the stored documents that were left
  out, so that they are not lost when the page is loaded again.
- One source for each fact: the sentences are written from the data, never the other way.

## Decided while building
- **`blocked_by`** is one of `no_company`, `report_time_passed`, `reported`, `no_key`,
  `no_price`, `no_budget` and `budget_too_low`. Each word is made together with its sentence,
  in the one place that decides it. The budget rule is still shared with `POST /runs`, whose
  409 stays a plain text. If several apply, a report that is out and the budget come before
  an unknown price, since another model would not help against them. After a 409, asking the chat again with an empty message gives the word.
- **`reading`** is `{documents, left_out, since, problem, warning}`. `problem` is
  `nothing_stored` or `all_too_long`, else null. `warning` is the same as a sentence and stands
  word for word in `estimate.warnings`, so that a page which says it itself can leave it out.
  This is no `blocked_by`, as documents can still be sent with the run.
- **If a cost is not known,** `estimate.warnings` holds nothing but the reason and that
  `warning`. With `no_key` and `no_price`, `reason` already says it.
- **`changed`** names the company with its report only if it is another one than in the draft
  that was sent. If the message was refused, it is the whole reply, and if the draft was only
  priced again, it is empty. After "start", it says that the chat cannot do that. The
  lineup as a whole is not in it, as it is in `draft`.
- **The left-out documents of an old run are not shown.** They are only known at the start.
  Nothing stores them, nor whether a run was given documents of its own. Working them out
  again would be a guess, since a report time that was corrected later moves the day from
  which documents count. It needs a new column or table.

## Done when
- Tests cover each word of `blocked_by` and each case of `reading`
- Lint, strict types and all tests pass
