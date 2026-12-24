# 038 A light, blue look

**Goal:** the app and the landing page take the look of another project of the owner: light, calm and
blue, with a dark version. Asked for on 24 December 2026. It replaces "dark and cinematic". What the
screens say and do stays as it is.

## The look
- **Page** light grey, **cards** white with a thin line, a soft shadow and round corners (18px).
- **One blue** for the main button, links, what is chosen and what is locked. Never for decoration only.
- **Header** white across the whole width, with a small blue square and the name on the left, and the switch for
  light and dark on the right.
- **Chosen** things are blue text or a light blue ground, no longer cream pills. Main buttons are blue with
  a radius of 10px. Second ones are white with a line.
- **Small headings** over groups: 12px, bold, wide capitals, grey. By style only, not typed in capitals.
- **Chat** as a white panel, its own answers as plain text, the owner's words in a light blue bubble, a
  round field with a round blue button.
- **States** as a dot with a word on a light tint: green, amber or red. Never by colour alone.
- **Type:** Inter for everything. Titles are bold and set tight. Sora goes.
- **Bull** stays orange. **Bear** becomes violet, because blue now means the app itself.

## Light and dark
- Light at first, whatever the system prefers, as in the other project. The switch is remembered in this
  browser. Without storage it works until the page closes.
- `data-theme="dark"` on `<html>`, set by a small file of our own before the first picture, so that
  nothing flashes. No inline script, because of the strict content policy.
- All colours come from `styles/tokens.css`. No colour stands in a component.

## Landing page
- Under a white header a large blue panel with round corners, white words in it, and a landscape of
  lines at its foot that moves gently.
- Then white and light grey sections, and a blue footer panel. It is always light.
- The samples stay invented and say so. There is a pause button, and a finished still picture for
  whoever prefers no motion.
- Headline: "Ask AI agents whether a share goes up", decided by the owner on 24 December 2026. The
  first picture asks the same question, so that title and picture tell one story.

## Limits
- Text has a contrast of 4.5 to 1, lines of fields and marks in charts 3 to 1, in both versions.
- Only the look is taken over. No code, picture, logo or text of the other project: it is private, and
  this repository is public.

## Done when
- Every screen works in both versions at 390, 1024 and 1440px, and no old colour is left.
- All checks are green, and code, look and browser have been reviewed.
