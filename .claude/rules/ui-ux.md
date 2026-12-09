---
paths:
  - "frontend/**/*.tsx"
  - "frontend/**/*.css"
---

# Interface and experience

What "good" means for this product is in `docs/ux/design-brief.md`: what the interface is for, how its users feel, the principles, where effort goes, and the key tasks. Known problems are in `docs/ux/findings.md`. Read the brief, and the open findings for the page you are about to change, before changing it.

These are the floor, not the design. Above the floor, use judgment and the brief.

## Look at what you built

Code that compiles says nothing about how a page looks. Before a visible change is called done, open the page, take screenshots at phone width (about 375 px) and desktop width (about 1440 px), and look at them: alignment, hierarchy, overflow, the empty and error states. Check dark mode when colours or tokens changed. Put a before and an after in the work item when a page changes visibly.

## Phone and desktop are one design

- Write the phone layout first; wider screens add to it. One set of components, never a separate mobile page, and nothing removed on a small screen.
- Touch: the main action and anything pressed often (a result, a timestamp, a navigation item) is at least 44 px tall. Nothing depends on hover; what hover shows is also reachable by tap and by focus.
- Text inputs use text of at least 16 px (smaller makes iOS zoom the page) and the right `type`, `inputmode`, `autocomplete` and `enterkeyhint`.
- A fixed bar respects the safe-area insets and never covers the focused element or the last row of content.
- State a user would want back (query, filters, tab, page) lives in the URL. Going back returns to the same place in the list.
- Motion explains a change of state, is short, and is off under `prefers-reduced-motion`.

## Design tokens

- Colours, radii, spacing and type come from the theme's semantic tokens (`bg-background`, `text-muted-foreground`, …). No raw hex values or palette classes in components. A new need (warning, success, search highlight) becomes a new token, defined for light and dark.
- Use the existing shadcn/ui component before making a new one. Changing a shared component is its own commit.

## Every data view has every state

Loading, empty, still processing, error and success are each designed and can each be seen.

- Never show "no results" while loading.
- An empty state says what will appear here and offers the action that fills it.
- An error says what went wrong in plain words and what the user can do; it keeps what they typed and does not blame them.
- A list works with one item, with many, and with very long text.

## Feedback

- Under a second: no indicator. A few seconds: a labelled spinner or a skeleton. Longer: this is background work, so show the stage (queued, downloading, transcribing, summarising) and let the user leave the page.
- A destructive action names what will be lost and labels its buttons with the outcome ("Remove channel", "Keep channel"). Prefer undo to a confirmation where possible.
- Link and button labels say what happens. No "Click here", no bare "More".

## Accessibility (WCAG 2.2 AA)

- Everything works from the keyboard, in a sensible order, with a visible focus that is not hidden behind sticky elements.
- Text contrast at least 4.5:1, controls and focus rings 3:1, in both themes. Colour is never the only signal.
- Every input has a label; every icon button has a name. Targets are at least 24 px.
- Results, "saved" and progress updates are announced (`role="status"`); errors use `role="alert"`.
- No horizontal scrolling at 320 px; the page survives 200% zoom.

Automated checks catch a minority of these. Tab through the task once by hand.

## English and Chinese text

- The page's `lang` is the interface language. Each title, summary and transcript block carries the `lang` of its content (`zh-Hans`, `zh-Hant`, `en`), or `lang=""` when unknown; without it Chinese can render with the wrong glyphs.
- Font stack: a Latin face first, then named system Chinese faces, then `sans-serif`. Style by language with `:lang(zh)`.
- Leave `word-break` at its default; add `overflow-wrap: anywhere` for long URLs and tokens. Truncate with CSS (`line-clamp`), not by counting characters.
- Reading text keeps a comfortable line length and line height in both scripts.

## Speed

- Reserve space for images and late content so the page does not jump.
- Long transcripts: try `content-visibility: auto` first, which keeps browser find-in-page working; virtualise only after measuring a problem.
- Optimistic updates only for cheap, reversible actions, with the failure shown if it is rolled back.
