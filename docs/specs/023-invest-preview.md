# 023 Preview: Invest

**Goal:** the owner sees how investing with the agents could look, and can judge the idea
before anything of it is built. The owner asked for it on 24 December 2026: put in some money,
the agents invest it, short term or long term. For now it is a mock and is not published.

## The page
`/invest`, inside the app, marked as a preview in the header.
- **Set up:** an amount, short term or long term, and the largest acceptable loss.
- **Plan:** which companies, what part of the money, why in one line with the sample forecast
  and its chance behind it, and what stays in cash.
- **How it went:** the value over time against the same money in an index fund, with the worst
  stretch, the list of positions, and the orders that wait for the owner's yes.
- **Before any real money:** the four conditions of the gate in `handover/PRODUCT.md`. This
  spec does not change them.

## Rules
- **Nothing is real.** Play money and invented companies. That stands at the top all the time
  and beside each group of figures.
- **Nothing leaves the page.** No broker, no request, no storage. A reload clears it.
- **Nothing is ordered without a yes.** The page shows that step. Pressing it only changes the
  sample on the screen.
- No promise of a return, and no advice. Losses are as easy to see as gains.
- Phone, keyboard, contrast, screen reader and reduced motion as in spec 008. The chart can
  also be read as a table.

## Done when
- All parts work at 320 to 1440 px, and the header stays on one line on every screen
- Tests show that no request is sent, that a yes changes only the page, and that all parts of
  the money add up exactly, with odd amounts too
- Lint, types, tests and build pass

## Decided while building
- **All parts at once.** Set up, plan and how it went stand on one page and follow each other at
  once, without a button and without pretending to calculate. How it went assumes that every
  purchase and sale so far got a yes, and says so.
- **The yes is shown on two later orders,** one sale and one purchase, each with its own answer.
  The plan only says that each purchase would wait. A yes moves money between positions and cash,
  so the total stays. It can be taken back. Another set up asks again.
- **What is invented on purpose and still open.** How the agents would split the money: here a
  lower loss limit means more cash, and nothing more is decided. What happens at the limit: here
  the agents stop buying and ask for a sale, because without a yes nothing is sold either. The
  limit counts from the money put in, not from the highest value.
- **Forecasts.** Only the two questions that exist are used: beat the estimate for long term, beat
  the index after the report for short term. Both look at one report. A forecast over a year or
  more does not exist yet.
- **No side wins every time.** With the first set up the agents end behind the index fund, short
  term ahead of it. Every sample has a bad stretch and at least one position with a loss. No
  sample reaches the limit. Fees and tax are left out, and the page says so.
- **Money in whole euros,** from €1,000 to €1,000,000. What rounding leaves over stays in cash.
  Typed amounts follow spec 016: "10.000" is refused with a hint to write 10000. While an amount
  cannot be used, the page stays at the last good one and says so.
- **The chart** is new, since the Lab has none over time. It takes the Lab's marks and its table.
  Agents are a full dot and a strong line, the index fund an open dot and a thin line. Its scale is
  in percent of the money put in. Gains and losses have the same colour, size and place.
- **The header.** Five screens do not fit beside the name on phones. Up to 440 px the sign of the
  app stands in for the name, and up to 800 px "preview" stands below its link. On the Run screen,
  the monthly budget goes to a second line below about 700 px, as before. While a run is on and
  its spending stands there too, that happens below about 1,220 px instead of 1,070.
- **Yes and no look the same,** so that the page leans towards neither.
- **Orders one at a time and an amount of the owner's choice** need the broker, which is not
  touched here. The public pages do not mention this screen.
