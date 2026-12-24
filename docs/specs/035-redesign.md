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
- **Typing is the second way.** What it cannot do it says, and its examples work.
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
- **"Who says what" is always about the team that counts,** the first real one that locked. If the
  owner picks another version, the large number is called by its team, and a line in the section says
  that it speaks about the first one. The saved price of the other version is not shown.
- **One model alone is asked only once.** "Ask one model alone" offers a model that has not answered
  the question alone yet: a judge of the usual team, then its other models, then those of saved
  teams. If none is left, the start page says before the start that this one will not count.
- **An answer that does not count** has a dashed bar, and a note says why.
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
- On a phone the word "preview" in the header is 11px and the tabs are 14px, so that all fit.

## Done when
- Tests prove the rules above
- Screenshots at 1440, 1024 and 390 pixels were compared with the approved pictures
- Lint, strict types, build and all tests pass
