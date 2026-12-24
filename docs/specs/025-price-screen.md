# 025 Frontend: questions about the share price

**Goal:** the owner asks "Will <company> close above <level> on <day>?", lets the agents forecast
it, compares that with Polymarket, waits, and sees how close it was. No figure is typed in, except
another price to beat. Built on the API of spec 022 and the screens of 008, 016 and 017.

## Ask
- Choose a company and how far ahead: about a week, a month or three months. The price to beat is
  the last close, or another one. Or pick a question that Polymarket asks as well.
- Then the page shows the exact question, its day, the last close and its day, and until when a
  forecast has to lock.
- If it cannot be asked, the page says why in plain words and what helps: no price stored yet and
  how to switch EODHD on, prices that are too old, a day outside the calendar, asked already.

## Run
- The Run screen, not a second one. It looks at `kind`, and says the right question everywhere.
- Before the start stands a hint about the trading hours, in German time. A forecast that locks in
  them keeps its score, but there is nothing to compare it with.

## The page of a question
- The question, the forecast in large figures, what each model answered, the arguments, and
  Polymarket's price beside it after the lock.
- Where it stands in words, such as "Waits for 25 January". Result and call come by themselves.
- "Look again" reads the stored close once more and needs a reason. No figure can be sent.

## The list and the Lab
- Open and past questions stand beside the reports, as a second part of that screen. The header
  keeps its five links.
- The Lab can choose the kind of question, and for prices how far ahead and which kind of price to
  beat. "Price only" takes the place of the base rate, with an explanation.

## Rules
- Those of 008, 016 and 017 hold here as well.
- What the pages about earnings say stays the same.
- No price of a prediction market before the lock, not even in an error.
- Which day, which deadline, right or wrong: all of that comes from the API.

## Done when
- Against the real backend with fake agents: ask, run, lock, close, result, look again
- Loading, empty, error and one part failing each read right, at 320 to 1440 px
- Lint, types, tests and build pass
