# Brief: continue Stockme in Claude Code

Continue building Stockme in this repository. Read `CLAUDE.md`, then
`handover/HANDOVER.md`: it says what exists, what is decided and what is open.
`handover/PRODUCT.md` is the product brief and `docs/design/m1/` holds the mockups.

## How to work
- Light factory: a short spec in `docs/specs/NNN-name.md`, code with tests on
  `factory/NNN-name`, one independent reviewer (a separate agent that did not
  write the code), fixes, then a pull request with plain words.
- Run independent work in parallel, each builder in its own git worktree.
- Backend pull requests: squash-merge yourself once checks are green and every
  "must fix" is fixed. Since 24 December 2026 this holds for frontend pull requests too.
- Never commit `.env` or a key. This repository is public.
- Never call a paid model in tests, and ask before the first real call to one.

## Work, in this order
What is done and what comes next is in `HANDOVER.md`, which is newer than this list.

1. **Prove the stack here.** `cp .env.example .env`, `docker compose up --build --wait`,
   open `/api/health`, then the backend checks from `CLAUDE.md`. If something cannot
   run, say exactly what and stop before building on it.
2. **Check for open pull requests** and finish them first, if any.
3. **Results and Lab API** (`005-results`). Record the outcome of an event against the
   estimate stored in the forecast, never the current one. Wire up
   `stockme/evaluation/`: scoreboard, calibration, leaderboard, base rate.
4. **Data sources** (`006-sources`), one connector per pull request, each with saved
   sample responses for tests: SEC EDGAR filings (declined by the owner since); earnings dates and estimates, saved
   daily so that history builds up; news; Polymarket prices, read-only and never shown
   to agents.
5. **Chat to lineup** (`007-chat`). "Research SAP with 5 judges" becomes a lineup with
   an estimated cost. Nothing starts before the owner confirms.
6. **Frontend** (`008-…`), only once `docs/design/m1/README.md` says approved. Start
   with Run, then Report and Lab, then the landing page and Coming next.

Steps 3, 4 and 5 can run at the same time.

## Answered by the owner on 23 December 2026
- The mockups are approved for now.
- The builder chooses the first 20 companies: `docs/specs/009-companies.md`.
- The monthly budget is set in the interface.

## Stop and ask before
Spending money, publishing forecasts, connecting a broker account, changing the
gate before real money, or changing a rule in the handover.
