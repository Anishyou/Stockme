# Stockme product brief

Copied on 23 December 2026 from the owner's working document. Where it differs from
the mockups in `docs/design/m1/`, the mockups are newer. For the look, the newest is
`docs/specs/038-look.md`: light and blue, and no 3D any more. "I" is the owner.

One AI agent, or as many as I choose, reads filings and news, argues both sides, and gives a probability for each upcoming earnings report. A 3D interface shows the argument as it happens. Every forecast is locked before the result and scored in public. Version 1 has a single user and trades on paper only. Real money, through Scalable Capital, is a later decision with its own gate.

## Problem and user

AI stock tools give confident answers but rarely show how often they are right. This project makes the track record the product.

The first user is the owner, who wants a sourced view on a company before it reports.

[TradingAgents](https://github.com/TauricResearch/TradingAgents) already covers analyst agents, a bull and bear debate, and backtests scored on return. Its page describes no scoring of probability forecasts. That is the gap here: calibrated probabilities, locked in advance, with a test of whether several agents beat one.

Returns are not the promise. [FINSABER](https://arxiv.org/html/2505.07078v5) tested LLM strategies on 100+ symbols over about two decades and found earlier reported gains deteriorate.

## Version 1 scope

For each covered company, the system answers two questions the day before earnings:

1. Will earnings per share (EPS) beat the consensus estimate?
2. Will the stock beat its home index (S&P 500 or DAX) in the first trading session after the report?

The first tests the research. The second tests whether it is worth anything to a trader, because a stock can fall after a beat.

| In | Out |
| --- | --- |
| 10 US and 10 German companies, then 100 in total | Other countries, for now |
| One-page report per company, with a source for every claim | Placing trades from the chat |
| Locked forecast log, public scoreboard and evaluation lab | Advice to other people |
| Paper portfolio | Real orders |
| One agent or any number per run, with a single-agent control | Login, sign-up and user management |

### Stock coverage

The long-term goal is every stock on Scalable Capital, which lists [more than 8,000](https://fr.scalable.capital/en/stock-trading). Coverage grows in three stages:

| Stage | Stocks | Condition to move on |
| --- | --- | --- |
| 1 | 10 US and 10 German companies | One full earnings season without missed forecasts |
| 2 | 100 across both countries | Results scored and cost per report known |
| 3 | Any stock on Scalable Capital, researched on request | Company documents available in that country |

At stage 3, only stocks with an analyst estimate can get a scored earnings forecast. The others get a research report marked as unscored.

## How it works

The default lineup is eleven agents: four analysts, a bull, a bear and five judges on different models, and a single agent gets the same data as a control.

*Diagram: Team and single agent face the same test (forecast flow · agent team and single-agent comparison)*

Dated sources · Filings, news, prices and estimates up to the day before earnings\
Filings analyst · Reads company reports\
News analyst · Finds what has happened\
Changes analyst · Compares the newest report with the one before\
Numbers analyst · Trends vs estimates\
Single agent · Same data, one call\
Bull · Strongest sourced positive case\
Bear · Strongest sourced negative case\
Judges, one or many · Each starts from the base rate and gives its own probability\
Combiner · Plain code, no AI: takes the median\
Locked forecast log · Time-stamped before the report and never edited\
Scorer and scoreboard · Plain code, no AI: compares each forecast with the actual result

Both routes write to the same locked log, so neither can be adjusted after the result.

### Choosing agents

Before a run I pick one agent or build a lineup of any size, setting each agent’s role and model. The number of agents has no limit; the spend does.

- The app shows an estimated cost before the run and stops at a set budget.
- Large lineups run in batches, so provider rate limits slow them down rather than break them.
- Every lineup keeps its own track record.
- Lineups that count towards the scoreboard are fixed before the season. Picking the best of many afterwards would reward luck.

### Combining the forecasts

Each judge gives its own probability without seeing the others. Plain code then combines them, so no model does the maths.

**Version 1 uses the median.** One broken or extreme judge barely moves it, and an odd number of judges gives a clear middle value.

| Method | Verdict |
| --- | --- |
| Median | Default: simple and robust to outliers |
| Geometric mean of odds | Challenger: uses every judge’s view and rewards well-supported confidence |
| Simple average | Logged for comparison; extreme judges pull it |
| Root mean square | Not used: it breaks probabilities. For judges at 60% and 80%, it gives a 70.7% chance of a beat and a 31.6% chance of a miss, which add up to 102.3% |

In [ForecastBench](https://arxiv.org/pdf/2409.19839), the geometric mean of odds scored 0.194 and the median 0.197, where lower is better. That gap is well within the margin of error, so our own results should decide.

- The app logs all three methods for every forecast at no extra model cost.
- The scoreboard method changes only between seasons, never after seeing a result.
- The spread between judges is always shown. A 69% from judges who agree means more than a 69% from judges who don’t.
- Models tend to [lean towards “yes”](https://arxiv.org/html/2402.19379v6). Each judge is therefore asked about both a beat and a miss, and the two answers are reconciled.

## Interface

The landing page is a 3D scene of a real forecast being argued, not decoration. The working idea is “weight of evidence”:

- Each agent is a glowing body orbiting a central forecast. Adding agents visibly fills the space.
- Each sourced claim flies in as a shard. Bull evidence pulls the forecast up and bear evidence pulls it down.
- When the judges’ forecasts are combined, the scene freezes into a solid object with the probability inside: the locked forecast.
- Scrolling moves from the scene into the scoreboard, where past forecasts stand as objects, right and wrong alike.

Clicking any agent or shard opens its text and source. Inside the app, reports and scores stay flat and readable; 3D is for the landing page only.

| Requirement | Target |
| --- | --- |
| Frame rate | 60 per second on a laptop, 30 on a mid-range phone |
| Headline readable | Within 2.5 seconds, before the 3D scene loads |
| Fallback | Still 2D version for reduced-motion settings and weak devices |

Suggested build: React, Vite and React Three Fiber.

### Workspace

The app has two modes: Run, for forecasting, and Lab, for testing and improving. It opens in Run, with chat on the left and the live flow on the right.

*Diagram: Chat on the left builds the run shown on the right (workspace sketch · sample values)*

Chat · Research SAP before it · reports. Use 5 judges. · 11 agents are ready. · Start the run? · Start run · Tell it what to do\
SAP, before earnings · Live spend against budget\
Filings · 1 agent, model A\
News · 1 agent, model A\
Numbers · 1 agent, model B\
Bull · 1 agent, model B\
Bear · 1 agent, model C\
5 judges, each on a different model · 58%, 64%, 69%, 70%, 72%\
69% likely to beat estimates · Median of five; judges range from 58% to 72%

- **Chat:** I say what I want, such as “research SAP with five judges”. It turns that into a lineup, shows the estimated cost and waits for my start.
- **Flow:** every step shows its role, model, number of agents and status. Large groups collapse into one step with a count.
- **Editing:** clicking a step changes its model or number of agents. Chat and flow always show the same lineup.
- **Result:** the combined probability, the range of the judges and a link to the full report.

## Models and access

[OpenRouter](https://openrouter.ai/pricing) is the default model provider. Anthropic and OpenAI can be added by setting their keys, with no code change.

| Environment variable (proposed) | Purpose |
| --- | --- |
| `OPENROUTER_API_KEY` | Default provider, required |
| `ANTHROPIC_API_KEY` | Optional direct access |
| `OPENAI_API_KEY` | Optional direct access |
| `RUN_BUDGET_USD` | Stops a run at this spend |

OpenRouter charges a 5.5% fee when credits are bought, and each key can carry its own credit cap. Its free models allow 50 requests a day, or 1,000 after buying $10 of credits, so they suit development.

There is one user and no login. The app that starts runs therefore stays on my own machine, and keys never reach the browser. Only the landing page and scoreboard go online, as read-only pages; otherwise any visitor could spend my credits.

## Broker: Scalable Capital

Scalable Capital offers an official connection for AI agents, called [Agentic Investing](https://de.scalable.capital/en/agentic-investing), through an MCP server and a [command-line tool](https://github.com/ScalableCapital/scalable-cli).

| Stage | Use | Access |
| --- | --- | --- |
| Version 1 | Quotes for the paper portfolio | Read-only |
| After the gate | Prepare an order for me to approve | Restricted, one order at a time |

- **Approval:** orders need my separate confirmation, which matches the gate below.
- **Login:** the command-line tool needs a new login at least every seven days, so it can’t run unattended for a whole season.
- **Separation:** agents that read news never get broker access. A hostile article must not be able to reach an order.

## Data sources

US data is available free. German estimates will probably need a paid source. Every item is stored with its publication time, so no agent sees anything dated after the forecast.

| Need | US | Germany |
| --- | --- | --- |
| Company reports | [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces): free, no key, [10 requests per second](https://www.sec.gov/edgar/searchedgar/accessing-edgar-data.htm) | Company investor pages first; [FinancialReports](https://financialreports.eu/filings/countries/germany/) offers German filings through an API |
| Earnings dates and EPS estimates | [Finnhub free plan](https://finnhub.io/pricing): 1 month of calendar | [EODHD calendar](https://eodhd.com/financial-apis/calendar-upcoming-earnings-ipos-and-splits), [about $20 a month](https://sentisense.ai/blog/best-earnings-calendar-apis-2026/); test German coverage before paying |
| News | Finnhub: [1 year of company news](https://nexusfi.com/d/data-providers/finnhub/) | To be chosen; company announcements first |
| Daily prices | To be chosen; the licence must allow publishing results | Same source as the US |

Germany differs from the US in two ways:

- **Reports:** there is no direct equivalent of the free SEC API. DAX, MDAX, SDAX and TecDAX companies must [report in German and English](https://live.deutsche-boerse.com/en/know-how/markets-and-segments/prime-standard-for-equities), so the agents can work in English.
- **Quarters:** for the first and third quarter, these companies owe only a [shorter quarterly statement](https://deutsche-boerse-cash-market.com/dbcm-en/primary-market/being-public/ipo-line-being-public/open-market/!ipo-21956-60156). Pick companies that publish EPS every quarter and have analyst estimates.

Finnhub’s free plan is listed with only four quarters of past EPS surprises, too few to estimate how often a company beats. Start saving estimates now, or pay for history.

## Success measures

The main measure is the Brier score: the average squared gap between the forecast probability and what happened. Lower is better.

The agent team has to beat two baselines on the same events:

- **Base rate:** always forecast the historical frequency, calculated separately for each country. Most large US companies beat EPS estimates in a typical quarter, so “70% likely to beat” may contain no insight at all.
- **Single agent:** one model call with the same sources. If the team doesn’t win, the extra agents aren’t worth their cost.

| Measure | Version 1 target |
| --- | --- |
| Forecasts locked before the report | 100% |
| Claims whose cited source supports them (sample of 50) | At least 95% |
| Calibration | Plotted for every season, good or bad |
| Model cost per company report | Recorded from day one, for team and single agent |

Twenty companies give 20 events a season, which proves the pipeline works but not that it has skill. That is why coverage grows to 100. A sound test that finds no improvement is still a useful result.

## Evaluation lab

The Lab is built alongside the forecasting pipeline from January. It turns each result into evidence for or against a change to a prompt, a model or a step.

*Diagram: A change goes live only if it beats the current version (improvement loop · 8 steps)*

Predict · Current and new\
Lock · Before the report\
Wait · Collect the result\
Score · Against baselines\
Review · Find repeated errors\
Change one thing · Prompt, model, step\
Test · Old and new together\
I approve · Or the change drops

Every forecast stores the exact version of its prompts, models, lineup and sources, so any result can be traced to what produced it.

### Three ways to learn

| Test | Speed | Good for | Weakness |
| --- | --- | --- | --- |
| Replay past quarters | Hours | Finding bugs and weak prompts | The model or its sources may already contain the answer |
| Weekly practice question: will the stock beat its home index over the next 5 trading days? | 1 week | About 20 new live results a week | Noisy, and a different question from earnings |
| Live earnings forecasts | 1 quarter | The only results that count | Slow |

Replays use saved copies of sources, never a web search with a date filter. [One audit](https://arxiv.org/html/2602.00758v1) found that date-filtered Google searches leaked later information for 71% of questions.

### Comparing with online predictions

[Polymarket](https://polymarket.com/finance/earnings) runs markets on whether US companies will beat earnings, and its [prices can be read without an account](https://docs.polymarket.com/market-data/overview.md). They give an outside probability for the same event.

- The market price is saved at the moment our forecast is locked, and only when the question and EPS figure match ours.
- Agents never see it. Otherwise they could copy the crowd and look skilful.
- Markets with little trading are flagged, because their prices mean less.
- German companies may have no market. They are compared with the base rate and single agent only.

The project reads these prices and does not bet.

### Rules for changing the pipeline

1. Look for errors that repeat. One wrong forecast proves nothing: a good 70% forecast is wrong 3 times in 10.
2. Change one thing at a time and write down the expected effect first.
3. Run the new version in the background on the same events as the current one.
4. Keep some past events unseen until the final check.
5. Switch only between seasons, if the new version scores better by more than chance would explain.

An agent may review mistakes and suggest changes. It can’t put them live; I approve each one.

Small gains take many results to prove. If the score difference between two versions typically varies by 0.10 per event, confirming a 0.02 improvement takes about 200 events.

## Extra features

| Feature | What it does | Guardrail |
| --- | --- | --- |
| Model leaderboard | Ranks the AI models used as judges by their Brier score | Compares models only on events they all forecast; no ranking until 30 shared results |
| What-changed detector | Compares a new company report with the previous one: new risks, dropped promises, changed wording on the outlook | Quotes both passages side by side, so I can check each change |
| Automatic post-mortem | After each result, an agent explains what the team missed and tags the cause | Suggestions go to the Lab; nothing changes without my approval |

The detector’s findings go to the bull and bear agents as evidence. Post-mortems feed the “find repeated errors” step of the Lab.

## Technical stack

The code lives in [Anishyou/Stockme](https://github.com/Anishyou/Stockme), a public repository. API keys stay in a local `.env` file that is never committed.

| Part | Choice |
| --- | --- |
| Frontend | TypeScript, React, Vite; React Three Fiber for the landing page |
| Backend | Python with FastAPI |
| Database | PostgreSQL |
| Running it | Docker Compose starts everything with one command |
| Checks | Linting, type checks and tests on every pull request |

### How it gets built

The work follows a lighter version of my factory skill: a short spec, code with tests, one independent reviewer, then a pull request.

- **Backend:** pull requests are merged once the checks and the review pass.
- **Frontend:** I approve the mockups before any frontend code is written, and I merge its pull requests.
- Backend and frontend run in parallel, joined by the API’s published schema.

## Milestones

The first live season is spring 2027. All dates are proposals.

| When | Milestone | Done when |
| --- | --- | --- |
| December 2026 | Mockups and backend foundation | Mockups approved; backend runs in Docker with tests passing |
| January 2027 | Data, single agent and scorer | One US and one German company run end to end, with sources and a logged forecast |
| February to March 2027 | Agent team, Lab mode and scoreboard | 20 companies run unattended in a rehearsal, started and watched in the chat and flow workspace |
| April to May 2027 | First live season | 20 locked forecasts per question, scored and published; 3D landing page live |
| July to August 2027 | Second season, 100 companies | Team, single agent and base rate compared |
| October to November 2027 | Third season, 100 companies | At least 200 scored events in total |
| December 2027 | Real-money decision | The gate below is passed or trading is dropped |

### Gate before real money

All four must hold:

- [ ] At least 200 scored events, all forecast live
- [ ] Better Brier score than both baselines on the stock-reaction question, with a 95% interval that excludes zero improvement
- [ ] Paper portfolio, priced in euros at Scalable Capital quotes, ahead of a matching mix of S&P 500 and DAX funds after fees, spreads and tax
- [ ] A fixed loss limit, and every order approved by me

## Risks

| Risk | Response |
| --- | --- |
| The model already knows past results from training | Count live forecasts only; use old quarters just to debug |
| Several agents share one model and make the same mistakes | Keep the single-agent comparison; put the judges on different models |
| Results in one season move together | Judge skill across seasons, not after one good month |
| News text contains instructions aimed at the agents | Treat sources as data; agents that read them get no other tools |
| Public forecasts count as investment recommendations | Check [BaFin’s rules](https://www.bafin.de/EN/Aufsicht/BoersenMaerkte/Marktmissbrauch/Anlagestrategie/anlagestrategie_node_en.html) first; until then, publish a hash before the report and the forecast after it |

## Open questions

- [x] Which 10 US and 10 German companies? See `docs/specs/009-companies.md`.
- [x] What is the monthly budget for models and data? It is set in the interface.
