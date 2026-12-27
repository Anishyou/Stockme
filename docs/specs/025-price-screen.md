# 025 Frontend: questions about the share price

**Goal:** the owner asks "Will <company> close above <level> on <day>?", lets the agents forecast
it, compares that with Polymarket, waits, and sees how close it was. No figure is typed in, except
another price to beat. Built on the API of specs 022 and 027 and the screens of 008, 016 and 017.

## Ask
- Choose a company and how far ahead: about a week, a month or three months. The price to beat is
  the last close, or another one. Or pick a question that Polymarket asks as well.
- While choosing, the page shows the exact question, its day, the last close and its day, and until
  when a forecast has to lock. Nothing is stored before "Ask this question".
- What is stored is what stood there. If it has changed meanwhile, the page shows the new terms and
  waits for another yes.
- If it cannot be asked, the page says why in plain words and what helps: no price stored yet and
  how to switch EODHD on, prices that are too old, a day outside the calendar, asked already.

## Run
- The Run screen, not a second one. It looks at `kind`, and says the right question everywhere.
- Before the start stands a hint about the trading hours, in German time. A forecast that locks in
  them keeps its score, but is not compared with price only. With other forecasts it is, if they
  lock in the same trading hours.

## The page of a question
- The question, the forecast in large figures, what each model answered, the arguments, and
  Polymarket's price beside it after the lock.
- Where it stands in words, such as "Waits for 25 January". Result and call come by themselves.
- "Look again" reads the stored close once more and needs a reason. No figure can be sent.

## The list and the Lab
- Each question says what we said and what came of it: right, wrong or no call, and the close. Also
  whether there are several versions, and whether fake agents made it up.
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

## Decided while building
- **Where it stands.** `/prices` holds the list, `/prices?ask` the form and `/prices?question=12` the
  page of one question. In the header it belongs to Reports, and a switch on top of both lists leads
  from one to the other. Runs are at `/?price=12&run=5`. Reports and price questions share their
  numbers, so the name in the address tells them apart.
- **The preview** follows each choice after a short pause, so that typing a price does not ask for
  every digit. The question before disappears at once, so nobody confirms the wrong one.
- **Polymarket's questions** are picked by day and price. If they fail to load, the page uses words of
  its own and not those of the service, since a price could be in them. After the lock, its price
  stands beside ours, and after the result both stand on one line from no to yes.
- **How close it was** is said in points: 64% and a yes are 36 points apart. The error of the Lab
  needs an explanation that has no room here, and one question proves little.
- **The cost** of a price run is worked out by the API for a saved lineup. The page saves a changed
  lineup after a short pause, and takes one that is there already if the agents are the same.
- **No documents by hand** for price questions, because the shown cost would not cover them. If
  nothing is stored, the page says how to get news. Past prices alone are enough to start (046).
- **The chat** knows only reports. On a price question it changes the lineup, and a company that it
  finds does not lead away from the question.
- **Trading hours** are worked out from the clocks of the exchange and shown in German time, because
  Europe and the United States change their clocks on different days. Holidays are not known in the
  page, so it says "usually".
- **The Lab** says "question" for "event", and names what new proof takes: other calendar months,
  quarters or years. Changing between reports and prices lets go of the chosen versions. Nobody is
  asked to record a missing close, because closes come by themselves.
- **Refusals** are recognised by their fixed word, and each has plain words of its own here. The
  sentence of the service only shows for a word that this page does not know.
- **Three requests for one page.** The question, its runs and its results load by themselves. While
  the runs are missing, the page says nothing about our forecast, not even that there is none.
- **Another currency.** A close in another currency than the question is neither above nor below.
- **After "Show all"** the keyboard goes on at the first new item, in every list that opens so.

## Known gaps
- Without a real key, the pages were only tried with invented prices, and Polymarket's list with an
  invented answer.
