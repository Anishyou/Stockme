# Mockups, milestone 1

**Status: approved by the owner on 23 December 2026, for now.** Changes may still follow.

| File | Screen |
|---|---|
| `Main.dc.html` | Landing page: the lock scene, a looping sample run, the track record |
| `Run.dc.html` | Run: chat on the left, live flow on the right |
| `Report.dc.html` | One company: forecast, arguments, what changed, and the result later |
| `Lab.dc.html` | Lab: error with uncertainty, calibration, leaderboard, ideas to test |
| `Next.dc.html` | Coming next: five upcoming features, each with a loop |

These are the visual spec, not code to reuse. They run only on the owner's design
canvas, because they need its `support.js`. Read the source for exact colours, copy,
timing and easing. Rebuild the screens in React; the landing scene in React Three Fiber.

## Decisions behind them
- Orange is the bull, blue is the bear, cream means locked or the main action. (Colours since then: see
  `docs/specs/038-look.md`. What the screens do still counts.)
- Motion explains something or it goes. The signature moment is the median: judges
  answer, outer answers drop out in pairs, the middle one is locked, everything stops.
- The number is hidden until the lock. Before it, the scene asks "Will it beat?".
- Loops run only while visible, can be paused, and are replaced by a finished still
  picture when the visitor prefers reduced motion.
- "Missed" is about the company. Our own result is a "right call" or a "wrong call".
- On phones, the flow comes first and the chat below it.
- All companies and numbers in the mockups are invented samples.
