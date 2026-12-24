# 019 Landing page and Coming next

> Since 24 December 2026 the pages have the light, blue look of 038. The 3D scene is gone, and what this
> file says about it no longer holds. See "The new first screen" at the end.

**Goal:** a visitor understands within a minute what Stockme does and why its record can be
trusted. The mockups are `docs/design/m1/Main.dc.html` and `Next.dc.html`.

## The pages
- **Landing page:** the lock scene in 3D, the four moves (read, argue, lock, score) as a
  looping sample run, wrong calls beside right ones, and the way into the app.
- **Coming next:** five planned features, each with a small loop.

## Rules
- **They can go online alone.** Both are static, ask no API and hold nothing of the app: no
  code that starts a run, no address of the backend. Going online itself is a separate
  decision of the owner and not part of this.
- **Everything shown is a sample and says so**, where it is shown. No real company beside an
  invented number. No promise of a return, and "not investment advice" on both pages.
- The words are true today. What is not built yet is called planned.
- 3D is on the landing page only. Its code loads after the text can be read, and the app never
  loads it. Without WebGL, or if it fails, a still picture says the same.
- Motion as in spec 008: only while visible, can be paused, and with reduced motion a finished
  still picture.
- Colours, type and easing from the tokens. Phone, keyboard, contrast and screen reader as in
  spec 008.

## Done when
- Both pages work in the built container, on desktop and on a phone-sized screen, with 3D,
  without WebGL and with reduced motion
- The text of the landing page is readable before the 3D code has arrived
- The app's own files have not grown, apart from the links
- Lint, types, tests and build pass

## Decided while building
- **Two pages beside the app.** `welcome.html` and `next.html` are entries of their own in the
  same Vite project, with their code in `frontend/src/site/`. nginx and the dev server give
  them the addresses `/welcome` and `/next`. They share the tokens, `ui/` and a few helpers
  with the app. A test follows every import and fails if they reach the app or the API, or if
  the app reaches three.js.
- **The link to the app** is `/`. It is the only thing on the pages that knows of the app, in
  `site/links.ts`. Before they go online without it, this link has to lead somewhere else. The
  host then has to give the two files their addresses at the root of a domain and send the
  security headers of `nginx.conf`, and `index.html` with its own files stays out.
- **The app's files.** The app loads the same code as before, plus one link, "About". What both
  use, such as React, is now a file of its own.
- **When there is no 3D:** reduced motion, no WebGL, code that does not arrive, a lost graphics
  context, or fewer than 18 frames a second for a second, and with a coarser picture for
  another one. Only frames that follow each other count. Then the finished
  scene is a drawing. This also happens on computers without a graphics card.
- **What the scene costs:** seven draw calls, at most 1.5 pixels per point, and noise that is
  looked up instead of worked out for every pixel. It draws nothing while it is paused, out of
  sight, or finished.
- **One switch for all motion.** "Pause the scene" and "Pause the loops" are the same switch.
  A press on the scene's own buttons plays it again.
- **Judges.** Up to 25, not 40 as in the mockup. Up to five show their numbers, also on phones. More
  would cover each other, so then only the card at the end shows the locked answer.
- **The status line** is read out only after a press, not each time the loop comes around.

### Words that differ from the mockup
| Mockup | Now | Why |
|---|---|---|
| Four moves, and no way to cheat | Four moves, locked before the result | Whoever owns the database can get around the lock (002), and no fingerprint is published yet. The page says both |
| Agents fight over one question | Will this company beat expectations? AI agents argue both sides | A run answers two questions |
| Analysts read company reports, news and estimates | …reports and news, and check them against the estimate | That is what they are told to do |
| 15 claims, all with a source | 15 claims, each with its source | Clearer |
| Wrong calls stay on the page | …stay in the record | No page with real results is public yet |
| Real results start in spring 2027 | The first real season is planned for spring 2027 | It is a plan |
| A locked forecast can't be changed | A locked forecast stays as it is | As above |
| Every judge runs on its own model | Every judge can run on its own model | The lineup decides |
| Planned for version 1 (ranking) | Waits for the first results | The scoring is built (003, 005) |
| Coverage: After version 1 | Step by step | 100 companies belong to version 1 |
| Everything stays on paper | Today there is no connection to a broker | There is no paper portfolio yet either |

The other plans now say "will". The dots for the coverage are to scale: each is 20 stocks.

## Known gaps
- Never seen on a real graphics card, in Firefox, in Safari or on a real phone.
- On a phone held sideways and at 200% zoom, the ball fills the first view and the headline
  comes below it.
- If the code of the scene hangs without an error, the place of the ball stays empty.

## The new first screen (038)
- **The picture.** The price of a share runs through a landscape of other prices to today. From there the
  bull (orange) and the bear (violet) pull towards "Surely up" and "Surely not", with the judges between
  them. At the lock the judges answer on a scale, the outer ones drop out in pairs, and a line of dashes
  runs to the middle answer, where a card says "Locked". It is dashed because a price and a chance are
  two things. Small labels say what is what: "Share price so far", "Today" and "Chance it goes up".
- **It fits into the window** with its buttons, from 1280 by 720 and from 360 by 740 on. The other prices
  stay faint and low, so that the scale stands on plain blue.
- **The words that belong together** are in `site/words.ts`: the headline, the sentence, the ends of the
  scale and the card. Another question changes this one place, and the headline in `welcome.html`.
- **The question is about a share price.** The owner chose "Ask AI agents whether a share goes up" on
  24 December 2026. The arguments, the four moves and the picture of the app fit it: "Last close" and
  "Closed at" stand where the estimate and the reported number stood. The text at the picture of the app
  says that the agents forecast earnings as well, and the track record mixes both, each card with its
  question. The table above shows the words of before.
- **Drawn on a plain canvas,** so three.js and its packages are gone. `scene/story.ts` knows what has
  happened, `scene/picture.ts` turns that into lines and dots, and `scene/paint.ts` or `scene/Still.tsx`
  shows them. The still picture is therefore the last moment of the moving one.
- **Kept:** lock, add a judge, late news that bounces off, replay, the loop with two samples, the status
  line that is read out only after a press, and the still picture where drawing fails or is too slow. It then shows what the visitor chose, and
  says so once to whoever has used it.
- **The focus is never lost:** when the buttons go, because drawing is too slow or the visitor turns motion
  off, it moves to the status line. The pause button stays until the focus has left it.
- **A press right after a button has changed its words** does nothing, because it meant the old ones.
- **Without JavaScript** both pages show their headline, a sentence and the way to the code.
- **Left out on purpose:** turning the scene with the pointer. The lines have no other side to show.
- **One pause button** in the header stops everything that moves. A press on the buttons of the picture
  plays it again.
- **No line runs through the words.** The picture measures where they end, for any headline. A test
  checks this at many moments, on a wide window and on a phone.
- **What it costs:** at most two points of the screen for each pixel, 30 pictures a second while the lines
  only drift, and none while the picture is out of sight, paused or in a hidden tab.
- **The picture of the app** is built from HTML with sample data. It says "Prediction market" where the app
  names Polymarket, because no real name stands beside an invented number.
- **Colours on the blue panel:** bull and bear have lighter lines there, in `site/look.css`, because the
  usual ones hardly stand out. They reach 3 to 1 also where the haze is thickest, which a test checks.
- **The four moves** stand finished on phones, where nobody sees more than one at a time.
