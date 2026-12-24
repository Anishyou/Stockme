# 031 Interface fixes

**Goal:** the interface says things once, in words that cannot mislead, and still helps when
something is missing or broken. The owner said on 24 December 2026 that it "seems off", and a
design review found why. Only what fits the approved mockups in `docs/design/m1` is changed.

## Rules
- **The answer that counts stands on the line.** After the lock, the middle answer is a cream dot
  with its number. The others keep their size and stay readable. With an even number of judges the
  median lies between two answers. It then has a shape of its own, and the two answers around it
  are marked.
- **A number always says of what:** "41% chance of a beat", and then the call in words. One place
  in the code holds the wording for the Run screen, reports, share prices and lists. The limits are
  those that the headline of a report had already: above 55% "will probably beat", below 45% "will
  probably not beat", else "could go either way".
- **Fake agents are named once on each screen,** in a band under the header, as soon as one agent
  behind the numbers on it is fake. Lists have the short mark "Test" on each row.
- **How to set something up is in one dialog.** Pages say in one sentence what is not connected.
- **An error has one notice,** with "Try again". It never shows the words of a crashed server.
- **One way to write a date:** "23 Jan 2027", with the time where it matters. The chat writes it
  the same way.
- **What cannot work is refused at once,** from a test in the browser on the same day: a currency
  that does not exist, a model of a provider that does not exist, and the second click of a double
  click on "Yes" in the Invest preview, which took the answer back.
- **No page promises what cannot happen.** A closing price comes by itself only while its source is
  connected.

## Done when
- Tests prove the rules above
- Screenshots at 1440, 1024 and 390 pixels were looked at
- Lint, strict types, build and all tests pass

## Not part of this
The owner decides first about new names for the tabs, another title or place for the start button
on the Run screen, a comparison with Polymarket there, the size of page titles, shorter texts in
the Lab, and the landing page.

## Decided while building
- With an even number of judges, the median is a square and not a dot, since no judge gave that
  answer. The line between the two middle answers is cream. If both gave the same answer, one of
  their dots is the median. In the lock scene, the two meet at the median and then go back.
- The band stays at the top while the page scrolls, so that no number can be read without it. With a
  mixed lineup it counts: "1 of these 10 agents is fake and makes up its answer, so the result is
  not a real forecast."
- Its link to the monthly budget only stands above a draft, and only while no limit is set.
- In the Lab the band is about the versions that are compared. Other versions carry the mark "Test".
- The list of reports needed to know whether a forecast was made up. So `GET /api/events` says
  `made_up` for each one: every locked forecast has a fake agent behind it. If one real forecast
  is there as well, there is no mark. The lists of runs say it for each run. There is no migration.
- The model picker asks `GET /api/providers`, so that no second list of names exists.
- 41 currencies are known, all in `api/schemas.py`. Rows from before with an odd code can still
  be read, and still get a result in that same code. The form only says so if a currency is not
  the usual one of the country.
- While the server is away, the Run screen shows its flow dimmed and nothing in it can be used. The
  page tries again by itself, and at once on "Try again".
- The API no longer names variables in `problem` of a source. The dialog in `connect/HowTo.tsx` is
  the only place in the interface with settings and commands.
- To what it does not understand, the chat answers with one sentence and one example. Where it knows
  what is wrong, such as two companies with the same name, it still says that.
- At widths of 901 to 1240 pixels the bar beside "Spent" goes away, because the number says the same.

## Known gaps
- The headline of a report still begins with the forecast that locked first, also if that was a test
  and a real one came later. The band says so.
- While the lineups cannot be loaded, the Lab cannot tell whether answers were made up. It says that.
- The API still accepts texts such as "This source is not connected yet" as the only reason. Whoever
  uses it without the interface finds the names of the settings in `.env.example`.
- The steps in the dialog are for this project on the owner's computer. Online they would not fit.
