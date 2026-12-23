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
