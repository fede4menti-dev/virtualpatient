# Design system: "clinical instrument" (v2, UI overhaul brief)

Status: v2 since 2026-12-14 (W-61), replacing v1 of 2026-12-13 (W-56) where the UI overhaul
brief differs. Source of truth for tokens: `apps/web/src/design/tokens.json`; the CSS
`apps/web/src/design/tokens.css` is generated from it (`uv run vp-tokens --write`).
Checks: `vp-tokens --check` (stale CSS or any listed pair below WCAG 2.2 AA fails CI),
`vp-lint-web-tokens` (no literal colours, type sizes, spacing, radii or weights in components),
`apps/web/e2e/ui-rules.spec.ts` (rendered pages).

## 0. v2 tokens at a glance (brief §3)

| Token group | Values | Notes |
|---|---|---|
| Fonts | IBM Plex Sans (variable, 100 to 700) for everything; IBM Plex Mono only for IDs, codes and hashes | OFL 1.1, licence texts in `apps/web/public/licenses/`. Plex digits are all the same width (checked: every digit advance is 600 units), so numbers line up. The packaged Plex subset has no slashed-zero feature; 0 and O differ in width, and Plex Mono's zero is dotted (render check 2026-12-14) |
| Type scale | 12 / 14 / 16 / 19 / 23 / 28 px (`text-xs` to `text-2xl`); body 14 px | Line height 1.45 body, 1.2 headings. Weights 400, 500, 600 only (browser bold is mapped to 600) |
| Spacing | 4 px grid; Tailwind steps 0, 1, 2, 3, 4, 6, 8, 12 for padding, margin and gap | Compact density (`html[data-density="compact"]`) makes the unit 3 px, about 25% tighter |
| Radius | 4 px (`rounded-sm`: inputs, buttons, chips), 6 px (`rounded-md`: panels) | `rounded-full` only for dots |
| Shadow | One level, `shadow-popover`, for popovers and menus only | Sections are separated by 1 px borders and surface shifts |
| Motion | 120 / 160 / 200 ms, `cubic-bezier(0.2, 0, 0, 1)` (ease-out) | No overshoot; one loop allowed (indeterminate run bar); all off under reduced motion |
| Neutrals | 11-step cool slate (OKLCH hue 240) | `neutral-50` to `neutral-950` |
| Roles | canvas, surface, surface-2, sunken, ink, ink-2, line, line-strong, accent (teal), focus | Light and dark tuned separately |
| Semantic | critical (red), warning (amber), info (blue), success (green): text, background and line colours each | Reserved for meaning; always with an icon and a word |
| Grades | A, B, C, D: their own plum family, apart from severity | Letter and icon, never colour alone |
| Categorical | 8 fixed slots, no red or amber | See below |
| Sequential | Viridis, 5 stops | Body map shades; organs keep a 3:1 outline |

**Contrast.** Every pair listed in `tokens.json` → `contrast` is checked in both themes by
`vp-tokens --check`: 31 text pairs at 4.5:1 or more, 10 UI pairs at 3:1 or more (2026-12-14:
all pass; the lowest are line-strong on dark canvas 4.09:1 and info-line on light surface
3.28:1). The browser test "every colour on screen comes from the token file" checks a full
result in light and dark.

**Categorical palette.** Chosen by a search over hue, lightness and order, then checked with the
dataviz palette validator (Machado 2009 colour-vision simulation, OKLab ΔE) on 2026-12-14:

| Slot | Light | Dark |
|---|---|---|
| 1 periwinkle | `#7c7bff` | `#6e69f3` |
| 2 olive | `#9ca911` | `#707900` |
| 3 cyan | `#00a0bb` | `#00a0bb` |
| 4 green | `#098926` | `#11ad32` |
| 5 magenta | `#96026d` | `#aa167d` |
| 6 blue | `#0061be` | `#077ef0` |
| 7 teal | `#13a692` | `#10b7a1` |
| 8 violet | `#8e47cd` | `#7f36bc` |

Adjacent pairs pass every check in both modes (worst colour-blind ΔE 14.0 light, 17.9 dark;
worst normal-vision ΔE 19.7 light, 19.5 dark). The first five slots also pass with all pairs in
play (worst colour-blind ΔE 12.5 light, 9.9 dark), which covers the interaction screen (the
drug plus up to four others). Some slots are below 3:1 on their surface, so every multi-series
chart carries direct labels or a table view. Red and amber are not in the palette: they mean
danger and caution.

**Superseded v1 rules.** P4 "all shades the same hue" (now: colours only from the tokens, with a
categorical palette for several series); P13 "nothing below 13 px" (now 12 px, the brief's
floor); P3/U1/U3/U4/U5/U6 motion (pulse, sweep, staged arrival, blur crossfade, rubber band
removed: the brief allows 120 to 200 ms ease-out only, no bounce, motion only to explain a
change); P16 tinted shadows (one popover shadow only); the 44 px button default (now 32 px on
desktop, 44 px on touch screens, at least 24 px in compact). Sections 1 to 6 below describe
v1 and are kept for history until each screen is redone.

## 0b. Component library (brief §4)

React components live in `apps/web/src/ui` and are shown, state by state, in Storybook
(`pnpm storybook`). Use these instead of building one-off markup.

| Component | Use it for | Notes |
|---|---|---|
| `Quantity`, `QuantityRange` | Any number shown to a clinician | ISMP formatting from `format.ts`; a derivation makes the value open its evidence |
| `ConfidenceBadge` | Every result | Letter, icon and words; never colour alone |
| `SeverityAlert` | Alerts | Critical needs Acknowledge; grouped count; evidence link |
| `PatientBanner` | Top of every patient screen | Sticky 36 px; missing values say "not recorded" |
| `EvidencePopover` | "How calculated" on hover or click | Formula, inputs, sources, verification status |
| `ProvenanceField` | Form fields | Typed, imported, derived or imputed (hatched) |
| `DataTable` | Lists over a screenful | Virtualised; sort, resize, pin, keyboard, CSV |
| `RegimenTimeline` | Dose schedules | Zoom; drag or arrow keys move a dose; Enter edits |
| `UncertaintyChart`, `SmallMultiples` | Concentration over time | Bands, thresholds, doses, shared crosshair, downloads, table view |
| `InteractionMatrix` | Drug by drug results | "Not assessed" differs from "None found" |
| `DrugSearch` | Picking a drug | Generic, brand, class or code; Tall Man; says if a model exists |
| `JobProgress`, `Skeleton`, `EmptyState` | Waiting and empty states | No spinner-only loading |

Checks: `pnpm e2e-storybook` runs axe on every story in light, dark and compact, compares each
story with its reviewed screenshot in `apps/web/e2e-storybook/__screenshots__`, and runs the
interaction tests. After a deliberate visual change, refresh the screenshots with
`pnpm e2e-storybook --update-snapshots` and look at every changed image before committing.

## 1. Direction

The app should feel like a calm, precise monitoring instrument in a theatre or ICU: dark
petrol and pale drape-teal surfaces, one signal colour for data and actions, red and amber only
when something is wrong. "Futuristic" comes from the instrument cues (live trace, readouts,
range bars, a sweep reveal), not from glow, gradients or neon.

- **One memorable thing:** the result arrives like a monitor reading. The headline readouts
  pulse once, the concentration trace sweeps in left to right, the supporting detail follows.
  Everything else is quiet.
- **Dense where needed, calm everywhere.** Hierarchy comes from type size and spacing, not
  from stacking cards.
- **Colour only for meaning** (SPEC §11.1): teal = data and actions; red = danger; amber =
  caution. Every coloured message also says its urgency in words (P14).

Avoided on purpose (generic tells): cream backgrounds with terracotta accents, near-black with
an acid accent, all-caps eyebrow labels, identical shadowed cards everywhere, gradient washes
as decoration, monospace for small labels, arrows appended to button text.

## 2. Tokens

### Colour (light / dark)

| Role | Light | Dark | Notes |
|---|---|---|---|
| Canvas | neutral-100 `oklch(0.966 0.008 218)` | neutral-950 `oklch(0.195 0.028 218)` | Page background |
| Surface | `#ffffff` | neutral-900 | Panels, inputs |
| Ink | neutral-900 | neutral-100 | Body text |
| Ink 2 | neutral-700 | neutral-300 | Secondary text; still AA |
| Line / line strong | neutral-300 / neutral-500 | neutral-700 / neutral-500 | Borders |
| Signal | `#006e80` | `#5ccbd6` | Actions, focus ring, selected state |
| Chart trace | `#0088a6` | `#22aab5` | Median line and band |
| Danger | `#b42318` | `#ff8a80` | With the word "Action needed" |
| Caution | `#8a5a00` | `#ffcc66` | With the word "Caution" or "Check" |
| Highlight (`<mark>`) | `oklch(0.88 0.14 95)` | same | Search matches (P9) |
| Sequential 1 to 5 (`--vp-seq-*`) | `oklch(0.7 0.1 205)` to `oklch(0.36 0.075 220)` | `oklch(0.48 0.07 216)` to `oklch(0.86 0.075 200)` | Body map organ level, low to high. One hue, lightness falls monotonically in light mode and rises in dark (the anchor flips). Checked with the dataviz palette validator (ordinal mode) against the page and the body fill in both themes: the faintest step is at least 2:1 against both (light 2.04:1 on the body fill, dark 2.37:1), steps at least 0.06 apart in lightness; an e2e test re-checks the rendered colours (M-31). Shade is never the only cue: every organ's value is in the list beside it and in its accessible name |
| Body / organ line | neutral-200 / neutral-600 | neutral-800 / neutral-400 | Body map figure and organ outlines, so the lightest shade still has an edge |

All neutrals are Tailwind's neutral ramp re-tinted to hue 218 (P4); lightness is unchanged, so
contrast is unchanged. Shadows are tinted with the same hue (P16).

Chart colours were checked with the dataviz palette validator (2026-12-13): `#0088a6` on white
4.14:1 (passes the 3:1 non-text contrast for a 2 px line, and the chroma floor); `#22aab5` on
the dark chart surface passes all checks. Charts have one series each, so no categorical
palette is needed; when one is, validate it the same way before use.

### Type

- **Atkinson Hyperlegible Next** (text) and **Atkinson Hyperlegible Mono** (code, record keys),
  variable weight 200 to 800, from `@fontsource-variable` 5.3.1. Designed by the Braille
  Institute for low-vision legibility: the zero is slashed and I, l and 1 are all different
  (checked by rendering a sample), which matters for doses and record keys (P7). Figures are
  tabular everywhere, so values line up.
- Licence: SIL Open Font License 1.1. The font files are bundled with the app; the licence
  texts ship with them in `apps/web/public/licenses/` (OFL condition 2). Commercial use with the
  app is allowed; the fonts may not be sold on their own.
- Scale: page title 30 px bold; section 20 px bold; result heading 24 px bold; readout value
  36 px; body 16 px; small 14 px; smallest 13 px (Tailwind's `text-xs` is raised from 12 px).
  Nothing visible is below 13 px or lighter than weight 400 (P13).

### Shape and space

- One container shape, `.vp-panel` (1 px line, 12 px radius, surface colour). Only raised,
  pressable things get a shadow (the primary button).
- Buttons 44 px tall (36 px small, 44 px on touch screens), 8 px radius, one line.
- Readouts: a row of panels split by 1 px lines, value large, unit and range quiet, a log-scale
  range bar (5th to 95th percentile) with the median marked.

## 3. Components (CSS classes)

| Class | Use |
|---|---|
| `vp-btn`, `vp-btn-primary`, `vp-btn-sm` | Buttons; one primary per form |
| `vp-input` | Text, number and select inputs |
| `vp-panel` | Grouped content |
| `vp-readout`, `vp-readout-value`, `vp-readout-unit`, `vp-range` | Headline numbers with their spread |
| `vp-notice` + `vp-tone-danger` / `vp-tone-caution` + `data-urgency` | Messages that need attention |
| `vp-grade`, `vp-grade-sm` | Confidence grade chip |
| `vp-fold` on `<details>` | Optional or expert content |
| `vp-quote` + `vp-hang` | Guideline text quoted word for word |
| `vp-actionbar` | Primary action sticks to the bottom on phones |
| `vp-progress` | Run in progress |
| `vp-stage`, `vp-pulse`, `vp-sweep`, `vp-busy`, `vp-icon-swap` | Motion (section 5) |

Charts (`BandChart`, `SensitivityChart`) draw at the real pixel width of their container, so
text is never scaled down on a phone; below 560 px they switch to a compact layout.

## 4. The rules and how each is met

P = polish rules (image 1), U = UX rules (image 2). "Test" names a check in
`e2e/ui-rules.spec.ts` unless stated; "Review" means judged by eye at each design change.

| Rule | How it is met | Check |
|---|---|---|
| P1 Fewer alignment lines | One left edge per page (title, tabs, form, results); panels align to it; no centred blocks inside left-aligned pages | Review (screenshots light, dark, phone) |
| P2 Meta tags and preview image | Description, theme colours, icon, touch icon, Open Graph title, description and a 1200x630 image stating research use only; `noindex` | Test "P2" |
| P3 24 fps or more | Animations move only transform, opacity, filter and clip-path. Exceptions: button colour/shadow (120 ms) and the `<details>` height (220 ms) | Test "P3" (reads every keyframe and transition in the stylesheet) |
| P4 All shades the same hue | Neutrals tinted to hue 218; the only other hues are danger, caution and the highlight | Test "P4" (every visible colour on a full result, light and dark) |
| P5 Buttons on one line | `white-space: nowrap`; short labels; tabs wrap as whole tabs | Test "P5" (every button and tab, desktop and phone) |
| P6 Eased gradients | The only gradient (phone action bar fade) uses six eased stops | Review |
| P7 Slashed zeros in code | The font's zero is slashed in text and mono | Review (render check, section 2) |
| P8 Fade overlaps as a group | A result being replaced dims as one layer (`vp-busy`), labelled as the previous result; readouts arrive as whole groups | Test "P8" |
| P9 Highlights stick out | Search matches in the Evidence Library are `<mark>`ed with a strong yellow, readable in both modes | Review; P4 test allows the highlight hue |
| P10 Use my design system | Colours only in `index.css`; components use tokens and classes | Gate: `vp-lint-web-colours` |
| P11 Keep the focus ring | 3 px signal outline on `:focus-visible`, never removed | Test "P11" |
| P12 Nothing scrolls sideways | Responsive layout; charts redraw at container width | Test "P12" (every page and a full result, 1280 and 390 px) |
| P13 No thin small text | Smallest size 13 px, weight 400 or more, including chart text | Test "P13" (measures rendered size, SVG transforms included) |
| P14 Urgency in words | Every notice carries `data-urgency` ("Action needed", "Caution", "Check"), shown before the message | Test "P14" |
| P15 Full screens in svh | The shell uses `min-height: 100svh`; nothing uses `100vh` | Test "P15" |
| P16 Tint shadows on colour | Shadows use the hue-218 tint, never neutral black | Review; P10 gate keeps them in the token file |
| P17 Hang the quote marks | CPIC recommendations (quoted word for word) hang the opening mark outside the text edge | Review |
| U1 Pulse to confirm | The readout row pulses once when a new result lands | Test "U1, U5, U6" |
| U2 Expand the same element | `<details>` opens in place and animates its height | Review |
| U3 Crossfade icons with blur | Light/dark toggle icons crossfade with blur | Review |
| U4 Rubber band past the edge | The chart crosshair stretches past the plot edge with a damped pull and springs back | Review |
| U5 Reveal with masks | The concentration trace sweeps in with a clip-path mask | Test "U1, U5, U6" |
| U6 Stage the focus | Heading and readouts first, then grade, check and chart; focus moves to the result heading | Tests "U1, U5, U6" and "U6" |
| U7 Fitts's law | 44 px targets; full-width primary button on phones, kept under the thumb by a sticky bar | Review; P5 test covers the buttons |
| U8 Hick's law | Doctor screen asks about 8 things; expert content is in folds and separate tabs; nav grouped, later sections hidden on phones | Review |
| U9 Doherty threshold | The run shows a moving bar and a seconds counter from the first frame | Test "U9" |
| U10 Comment tips | Not applicable (instruction to ignore) | None |

Reduced motion: with `prefers-reduced-motion: reduce` nothing animates (test "U1, U5, U6"
checks there are no running animations). Accessibility: axe (WCAG 2.2 AA) runs on a full
result in light and dark, and again after the motion has settled.

## 5. Motion

| Moment | Effect | Duration |
|---|---|---|
| New result | Children arrive in order (90 ms apart), readouts pulse, trace sweeps in | 320 ms each, sweep 900 ms |
| Run in progress | Indeterminate bar + seconds counter; previous result dimmed and labelled | Until done |
| Open a fold | Height grows in place, chevron turns | 220 ms |
| Theme switch | Icon crossfade with blur | 200 ms |
| Crosshair past an edge | Damped pull, springs back | 220 ms |

Tests run with reduced motion by default (`playwright.config.ts`) so screenshots and axe see the
settled page; the motion test turns motion on in its own browser context.

## 6. Adding a page

1. Page title `text-3xl font-bold tracking-tight`, sections `text-xl font-bold`.
2. Group content in `vp-panel`; put optional or expert content in `details.vp-fold`.
3. Use `vp-notice` with a tone and `data-urgency` for anything that needs attention.
4. One `vp-btn-primary` per form, inside `vp-actionbar` if the form is long.
5. Run `ui-rules.spec.ts`; add the page to its route list if it is not in `NAV`.
