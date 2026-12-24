# 035 Redesign: ask in one row, see who says what

**Goal:** the owner chooses a question in one row and presses start, and then sees at a glance what
our agents, Polymarket and one model alone say, and later who was closest. The owner approved this
on 24 December 2026 with "build it like in the pictures". It changes the mockups in
`docs/design/m1` where they differ. The backend of the comparison is 034.

## Rules
- **One row to ask.** The kind of question, the company, for a share how far ahead, and the start.
  Below it one line says the exact question, how many agents and what it will cost, or what is
  missing and what helps. Nobody visits another page first.
- **Choosing stores nothing.** A question about a share is stored for good, so it is asked only with
  the press on start, with the terms that stood there. If they changed, nothing starts.
- **What protects a start stays:** no double start, budget and keys, the settling pause, a lost
  answer, no start at an old price.
- **Typing is the second way.** It fills the same row, for a share too: "SAP in a month with 9
  judges". It stores and starts nothing. What it cannot do it says, and its examples work.
- **No made-up answer passes for a real one.** The test mark belongs to each question, because fake
  agents can have answered only one of the two about a report.
- **Who says what:** three rows on one scale from 0 to 100%, and one sentence. A row without an
  answer stays and says why. One model alone is only prepared from there, never started.
- **Names.** Ask and Forecasts (Share prices, Earnings). "Team" for what the code calls a lineup.
  Old addresses keep working.
- **The Lab** puts each opponent directly beside our agents, on the questions that both answered.
  Bare errors never share a scale. Every limit is still said, most of them behind "How this is worked
  out".
- **One scale of type, one left edge.** The sizes stand in `styles/tokens.css`.

## Decided while building
- **Two calls behind one press.** Start first stores the question, then starts the run. If the
  second fails, the page says that the question is stored, and the next press starts only the run.
- **The cost of a question that is not stored** comes from
  `POST /api/companies/{id}/price-questions/estimate`, which stores nothing.
- **The team is saved before the question,** because a question can never be taken back.
- **The settling pause covers what a press would store.** If the level, the day, the last close or the
  cost of a new question changes, the button takes no press for a second, although its words stay.
- **Typing.** A message that names no kind of question keeps the one that is chosen on the page. The
  answer says what was understood. The rules are in 007.
- **Which shares can be asked about.** The list of companies has the groups "Ready" and "No current
  price yet", each with its number. The same function decides this for `can_ask_share` in
  `GET /api/companies` as for the preview, with one query for each country.
- **Names of models.** `lib/models.ts` turns `anthropic:claude-sonnet-5-6` into "Claude Sonnet 5.6", and
  says "via OpenRouter" where that is so. A name that it does not know stays as it is written, so two
  models never look the same. The exact name stands in a title and in the details, and is what one types.
- **A run of this question that is on** is said beside the start button, also right after the Back
  button. Until that is known, nothing starts.
- **An address with a run that is not about its question or report** says that there is no such run.
- **On a phone the chat comes last,** for the eye and for the keyboard. After a message, its answer
  and the input stay in sight while the page above changes, until somebody scrolls away.
- **No key throws a result away by accident.** When a run ends, the keyboard goes from the main button
  to the result, or to the word about it if the visitor has scrolled away from there.
- **After the result** the page says "38 points short of a sure yes", which does not contradict a right
  call, and says the call once.
- **"Who says what" has short lines.** "Not asked yet." stands there, the rules one press further under
  "Why". That an answer does not count, and why, is never only behind that.
- **"Who says what" is always about the team that counts,** the first real one that locked. If the
  owner picks another version, the large number is called by its team, and a line in the section says
  that it speaks about the first one. The saved price of the other version is not shown.
- **One model alone is asked only once.** "Ask one model alone" offers a model that has not answered
  the question alone yet: a judge of the team that locked first, then of the usual one, then those of
  saved teams. It is real if that team is real, whatever the settings say, and the page says so if it
  knows no real one. If none can count, the start page says that before the start.
- **It reads exactly what the agents have read,** through `documents_of_run` (034). The page lists those
  documents, and none can be added. This is so for every draft with one judge and nobody else, however
  it came about: from the link, after a run, by typing or by taking agents away. Nothing starts until
  it is known whether a team has locked.
  - If documents were added by hand before, it reads those, and the page says that it will not count.
  - A real model beside a test reads what is stored now, because a test can have read made-up documents.
  - If more agents are added, a line says that it is a team now and reads what is stored now.
- **The draft of one model alone is only for its question.** If another company or span is chosen, the
  usual team is back, and the page says so.
- **An answer that does not count** has a dashed bar, and a note says why.
- **The Lab opens on share prices,** as Ask does, and its headline names both sides.
- **The caution about few results** stands in the box of a finding, because that is the first claim on
  the page.
- **The Lab begins with a team.** One model alone comes first only if the owner picks it.
- **Near the middle there is no right or wrong.** Between 45% and 55% a forecast "could go either
  way", so after the result the page says "Too close to call" and how far off it was. The score
  stays as it is.
- **Until the server names the usual team,** the start page says nothing about real or fake, shows
  no cost and starts nothing.
- **Asking about another price** keeps its own page, where a press stores the question.

## Known gaps
- The band of a finished run does not repeat the three rows, only a link to them. The service
  answers for a question, not for a run.
- The public pages keep their own larger sizes.
- If a question has been asked already, the browser notes the answer 409 of the preview in its
  console. The page handles it.
- On a phone the word "preview" in the header is 11px and the tabs are 14px, so that all fit.

## Done when
- Tests prove the rules above
- Screenshots at 1440, 1024 and 390 pixels were compared with the approved pictures
- Lint, strict types, build and all tests pass
