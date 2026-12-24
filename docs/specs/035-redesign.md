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

## Done when
- Tests prove the rules above
- Screenshots at 1440, 1024 and 390 pixels were compared with the approved pictures
- Lint, strict types, build and all tests pass
