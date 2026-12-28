# 008 Frontend: foundation and Run

**Goal:** the owner opens the app, builds a lineup by chat or by hand, sees its cost,
confirms, and watches the agents work until the forecast locks.

The mockup is `docs/design/m1/Run.dc.html`, approved by the owner on 23 December 2026.
Its README holds the decisions behind the look. Other screens follow in later pull
requests; the foundation here must carry them.

## Foundation
- `frontend/`: TypeScript (strict), React, Vite. Colours, type, spacing and easing from
  the mockups live in one place.
- Types for the API are generated from its published schema and checked in. A check
  fails if they are out of date.
- `docker compose up` also starts the interface, reachable from this machine only.
- Pull requests check lint, types, tests and build of the frontend.

## Run
- Chat on the left, live flow on the right; on phones the flow comes first.
- Choose an event, draft a lineup by chat (`POST /api/chat`) or by clicking a step to
  change its model or number of agents. Chat and flow always show the same draft.
- The estimated cost is shown before the start, with what it assumes. Nothing starts
  without a click on the start button.
- During a run: every step with role, model, number of agents and state; spend against
  budget; claims with their source; cancel. Large groups collapse into one step.
- The number is hidden until the lock. The signature moment is the median: outer answers
  drop out in pairs, the middle one is locked, everything stops.
- A failed, cancelled or refused run says why, in plain words.
- The owner can set the monthly budget here (spec 010).

## Rules
- Text from agents and documents is shown as text, never as HTML. Links from documents
  open only if they are http or https, in a new tab without a reference to this one.
- No key and nothing secret ever reaches the browser. A forecast's `statement` holds the
  salt, so it is not shown before the report.
- Motion explains something, runs only while visible, and is replaced by a still picture
  when the visitor prefers reduced motion.
- Usable by keyboard, readable contrast, states not told by colour alone.
- Invented sample data never looks like a real result.

## Done when
- Against the real backend with fake models: draft, confirm, watch, locked forecast
- The same on a phone-sized screen and with reduced motion
- Lint, types, tests and build pass

## Decided while building
- **Stored documents.** A run without documents added by hand reads the stored ones. The page
  says before the start how many there are. Documents added by hand take their place, they do
  not join them, and the page says that too. If nothing is stored, or all of it is too long,
  the start is blocked and the main button adds a document. A question about the share price
  can still run on past prices alone (046).
- **A click starts what the page shows and prices.** A price holds for a minute. The page asks
  for a new one before that, but not in a hidden tab, and nothing starts at an older one.
- **No "Run it again".** The mockup has it, but there it takes the place of "Cancel the run",
  so a second press on cancel could pay for a new run. After a run the button is "Prepare
  another run". It leads to a draft with the same agents and documents and a new price. For a
  second after its text has changed, the button takes no press.
- **A lost answer to a start.** The page looks for the run for a minute before it offers the
  start again, and even then says that there may be two.
- **What a forecast was about.** The estimate and the date above a locked run are those of the
  forecast. The API does not have them for a run that is still on, so there they are those of
  the event, loaded again after the start.
- **The judges' line.** With an even number of judges the two middle dots meet at the median.
  The number that locks is the median, never the answer of one judge.
- **The Back button** of the browser leads from a run to the draft before it.
- **The market price** stands beside the forecast, smaller, and only when the lock scene is over.
  The page asks for it until it is there, for a minute at most. If nobody was asked
  (`not_covered`, `not_asked`), it says nothing.
- **Each fact once.** The chat shows what a message has changed (`changed`, 015). Cost, warnings
  and why a draft cannot start stand beside the start button. Without a company the page has
  none of that, so the chat shows the whole reply. After a refused start the page asks the chat
  what is in the way, and shows the refusal itself only if the chat sees nothing.
- **An empty database** shows the starter command (009) and where an earnings date can be added,
  since there is no form for either.
