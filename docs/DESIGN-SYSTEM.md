> **Being replaced.** The redesign direction is The Sheet, chosen 2 Dec 2026 and specified in
> `DESIGN.md` at the repo root. This file describes the live UI until that ships; new UI work
> follows `DESIGN.md`.

# Field Day design system

A small system: a palette, a type scale, one icon set, a logo, and a handful of
components that every screen is built from. The live version, rendered with the
real tokens, is at **`/design`** in the app (not linked from the nav).

Where things live:

| What | File |
|---|---|
| Colour tokens (light + dark), type roles | `frontend/src/styles/globals.css` |
| Tailwind mapping of tokens, fonts, sizes | `frontend/tailwind.config.js` |
| Icon vocabulary (nav, status, direction, stats) | `frontend/src/design/icons.js` |
| Logo, wordmark, sport glyphs, splash | `frontend/src/components/brand/` |
| Data components (badges, avatars, pick cards…) | `frontend/src/components/data/` |
| App frame (sidebar, tab bar, slip rail) | `frontend/src/components/layout/AppShell.jsx` |
| Imagery policy (server side) | `backend/core/branding.py` |

**The rule:** a screen never restyles an existing idea locally. If a pick,
a team, a side of a line or a bet status needs to look different, change the
component, and every screen changes with it.

---

## 1. Logo

The **pennant-F**: a flag on a pole that also reads as an F. Magenta square,
white pole and pennant, blush lower pennant.

| Use | Component | Where |
|---|---|---|
| Lockup (mark + wordmark + NFL·NBA) | `<Logo size="md|lg" />` | Sidebar, splash |
| Compact (mark + wordmark) | `<LogoMark size={26}/><Wordmark size="sm" showSports={false}/>` | Phone header |
| Mark alone | `<LogoMark size={n} />` | Favicon, app icon, avatars |

- Clear space: half the mark's width on every side. Minimum size: 16px.
- Put it on canvas, surface or ink. Never on the over/under colours or on photos.
- Don't recolour, outline, rotate or stretch it.
- Source of truth: `frontend/public/brand/mark.svg`. After editing it, run
  `npm run icons` to regenerate `favicon-32.png`, `apple-touch-icon.png`, the
  PWA icons (192, 512, maskable) from it. `index.html` inlines the same mark
  in a pre-JavaScript splash, because a Render cold start can take ~30 seconds
  and that splash is often the first thing a visitor sees. If the mark changes,
  update that inline SVG too.

## 2. Colour

Magenta brand on warm "ink" neutrals. Colour does **three jobs, and they never
mix**:

| Job | Tokens | Means | Paired with |
|---|---|---|---|
| **Brand** | `accent`, `accent-text`, `brand-bright`, `blush` | "This is Field Day" – primary buttons, active nav, focus | – |
| **Direction** | `over` (teal), `under` (orange) | Which side of a line | Arrow ↑/↓ and the word |
| **Outcome** | `positive`, `negative`, `warning` | What happened / availability | An icon, always |

Why teal/orange for direction instead of green/red: over isn't "good" and under
isn't "bad", and a pending Under shown in red reads like a loss. Green/red stays
reserved for outcomes. Teal vs orange also survives the common colour-vision
deficiencies better than green vs red, and every direction and outcome is
labelled with an icon anyway, so no meaning depends on colour alone.

Magenta is never used for data. If a number is magenta, it's a link or a
selected control.

### Tokens

Tokens are RGB triplets (`--fd-accent: 214 26 102`) so Tailwind opacity
modifiers work: `bg-accent/10`, `bg-over/12`.

| Token | Light | Dark | Use |
|---|---|---|---|
| canvas | `#FFFFFF` | `#0E0B0D` | Page |
| surface | `#FCF8FA` | `#181216` | Cards |
| elevated | `#F5EEF2` | `#21191E` | Hover, inputs, chips |
| line | `#EBDDE4` | `#33262D` | Borders |
| content | `#1D1519` | `#FBF4F7` | Primary text |
| muted | `#5B4852` | `#CDB9C3` | Secondary text |
| subtle | `#7A6570` | `#A18C97` | Meta text |
| accent | `#D61A66` | `#E0226F` | Fills (white text on it) |
| accent-text | `#B8104F` | `#FF5C9D` | Brand colour as text |
| brand-bright | `#FF3D8B` | `#FF3D8B` | Logo and large marks only |
| blush | `#FFE3EE` | `#FFE3EE` | Logo's second pennant |
| over | `#0F766E` | `#2DD4BF` | Over |
| under | `#C2410C` | `#FB923C` | Under |
| positive | `#157035` | `#4ADE80` | Won |
| negative | `#C41E1E` | `#F87171` | Lost, out, errors |
| warning | `#9E4608` | `#FBBF24` | Questionable / doubtful |

### Contrast (WCAG 2.1, computed from the tokens)

Every text colour clears AA (4.5:1) on every background it's used on, in both
themes. Lowest figure per token:

| Token | Light (worst bg) | Dark (worst bg) |
|---|---|---|
| content | 15.7 | 15.9 |
| muted | 7.4 | 9.3 |
| subtle | 4.7 | 5.5 |
| accent-text | 5.7 | 5.9 |
| over | 4.8 | 9.2 |
| under | 4.5 | 7.6 |
| positive | 5.4 | 9.9 |
| negative | 5.2 | 6.2 |
| warning | 5.5 | 10.3 |
| white on accent | 5.0 | 4.54 |

The `/design` page recomputes these live against the current canvas.

**Gotcha:** Tailwind silently drops opacity modifiers that aren't in its scale.
`bg-over/12` produced no CSS until `opacity: { 12: "0.12" }` was added to the
config. That's why every "soft" badge on the live site was transparent before
this pass. If you use a new step (`/15`, `/35`…), add it to the scale and
check it actually appears in the built CSS.

## 3. Type

Two families:

- **Barlow Condensed** (self-hosted via `@fontsource/barlow-condensed`) for
  things you *glance at*: headings, lines, percentages, scores. Condensed, so a
  "274.5" fits in a pick card at a size you can read across a room.
- **Inter** for things you *read*: labels, names, body copy.

All numbers use tabular figures (`.tnum`, and built into the stat roles) so
columns line up.

| Class | Family / weight | Size | Use |
|---|---|---|---|
| `.type-hero` | Barlow 700, uppercase | 2rem → 2.75rem at `sm` | Home hero only |
| `.type-section` | Barlow 700, uppercase, tracked | 1.125rem | Section and page titles |
| `.type-stat-xl` | Barlow 700, tabular | 2.75rem | The single key number on a screen |
| `.type-stat-lg` | Barlow 700, tabular | 2rem | Projection, probability in detail |
| `.type-stat-md` | Barlow 700, tabular | 1.375rem | Lines and % on cards |
| `.type-title` | Inter 600 | 0.9375rem | Player / market names |
| `.type-body` | Inter 400, muted | 0.875rem | Body |
| `.type-meta` | Inter 500, subtle | 0.75rem | "WR1 · KC @ BUF · Sun 8:20 PM" |
| `.type-overline` | Inter 600, uppercase, tracked | 0.6875rem | Labels above groups |

Casing: sentence case for everything written in Inter ("Receiving yards", not
"Receiving Yards"). Uppercase is reserved for the Barlow roles and overlines.
`marketLabel()` in `design/icons.js` turns API market ids into sentence case.

## 4. Icons

One set: **Lucide** (already a dependency), outline, 2px stroke, sized 14/16/18/20px.
Football and basketball glyphs, which Lucide lacks, are drawn to the same 24px
grid and stroke in `components/brand/SportIcon.jsx`.

Everything is mapped in `design/icons.js`. Components import from there, not
from `lucide-react` directly, so each meaning has one icon:

| Group | Mapping |
|---|---|
| Nav | Home `House`, Games `CalendarDays`, Picks `TrendingUp`, History `ClipboardList`, Settings `Settings` |
| Bet status | Pending `Clock3`, Won `CircleCheck`, Lost `CircleX`, Push `CircleMinus`, Void `Ban` |
| Direction | Over `ArrowUp`, Under `ArrowDown` |
| Stat category | Passing `Send`, rushing `Footprints`, receiving `Hand`, targets `Crosshair`, TD `Flag`, kicking `Goal`, points `CircleDot`, rebounds `Repeat`, assists `Handshake`, blocks `Shield`, shooting `Target`, combos `Sigma`, spread `ArrowLeftRight`, moneyline `Trophy` |

Icons **replace** words only in nav, bet status and direction. Stat icons sit
**beside** their label, never instead of it, because "receiving yards" and
"receptions" share an icon on purpose (the icon names the category, the label
names the market).

## 5. Imagery

**Default: originals.** Teams render as `TeamBadge` (the abbreviation in the
team's own colours with a secondary-colour keyline). Players render as
`PlayerAvatar` (initials on a tint of their team colour, ringed in that colour).
Both work at every size and never 404.

**Real logos and headshots sit behind server-side switches**, both off by default:

| Env var (Render) | Effect |
|---|---|
| `SHOW_TEAM_LOGOS=true` | API sends `logo_url` in team brands; `TeamBadge` shows the logo |
| `SHOW_PLAYER_HEADSHOTS=true` | API sends `headshot_url`; `PlayerAvatar` shows the photo |

The switch lives in `backend/core/branding.py`, not the frontend, so turning it
off stops the URLs being sent at all. The components don't know the policy.
They draw what they're given and fall back to the original if an image fails
to load.

Team colours are always sent: a team's colours are not a protected mark on
their own.

### Why off by default (licensing research, Sept 2026 — not legal advice)

- **Names and stats** are fine to use. *C.B.C. Distribution v. MLB Advanced
  Media* (8th Cir. 2007) held that the First Amendment protects using player
  names and statistics in fantasy games over publicity-rights claims.
  [Loeb summary](https://www.loeb.com/en/insights/publications/2007/10/cbc-distribution--marketing-inc-v-major-league-b__),
  [Harvard JOLT digest](https://jolt.law.harvard.edu/digest/major-league-baseball-advanced-media-v-cbc-distribution-and-marketing).
- **Headshots carry two separate rights.**
  1. *The photo.* The nflverse `headshot_url` points at NFL-hosted images
     ([nflreadr roster dictionary](https://nflreadr.nflverse.com/articles/dictionary_rosters.html));
     the NBA URLs are ESPN's CDN. The data being open-licensed doesn't license
     the photographs it links to, and ESPN's site terms don't grant reuse.
  2. *The likeness.* Player images are group-licensed by the unions: the NFLPA
     for uses of six or more players
     ([GLA FAQ](https://nflpa.com/active-players/faq/what-is-the-gla),
     [licensing](https://nflpa.com/partners/licensing)), and the NBPA through
     THINK450 ([licensing](https://www.think450.com/licensing)). An app showing
     every rostered player is well past those thresholds. The NFLPA sued a
     trading-card company over this in 2026
     ([Sportico](https://www.sportico.com/law/analysis/2026/nflpa-leaf-group-licensing-lawsuit-industry-implications-1234891835/)).
- **Team logos are trademarks**, and in the betting category the NFL licenses
  them only to its approved sportsbook partners
  ([NFL](https://www.nfl.com/news/nfl-announces-agreements-with-four-approved-sportsbook-operators)).
  A betting-adjacent app showing them looks like an implied endorsement, which
  is the thing trademark law cares about.

Practical reading: fine for a private app among friends; get a license (or
keep them off) before promoting it publicly or charging for it.

## 6. Layout

One shell (`AppShell.jsx`), three widths:

| Width | Navigation | Bet slip |
|---|---|---|
| Phone, < 1024px | Header (logo, league switch, account) + bottom tab bar | Bar above the tabs → sheet |
| Desktop, 1024–1279px | Left sidebar (logo, league switch, nav, account) | Floating bar bottom-right → sheet |
| Wide, ≥ 1280px | Left sidebar | Always-open right rail |

Content is capped at `max-w-6xl`. Grids step up at `sm` (640) and `lg` (1024).
The slip is mounted once in the shell, so it's visible from every screen.

## 7. Components

| Component | Shows |
|---|---|
| `TeamBadge` | A team (original badge or licensed logo) |
| `PlayerAvatar` | A player (initials or licensed headshot) |
| `DirectionTag` / `DirectionToggle` | A side of a line / choosing one |
| `ProbabilityBar` | Hit probability, in the side's direction colour |
| `FairLine` | The headline number for a market: the 50/50 line, average second |
| `LineStepper` | The one line input: steps between half-point ladder rungs, priced instantly |
| `ProjectionBreakdown` | "How we got here": the engine's own steps, which add up to the projection |
| `RecentGamesChart` | Last N games as bars with the line across; over/under colour = which side it landed |
| `StatusBadge` | Bet status, icon + word + outcome colour |
| `PickCard` | A Top Pick (Home and Picks) |
| `GameRow` | A fixture with badges, kickoff, spread and total (Home and Games) |
| `StatTile`, `HitRateMeter`, `OverUnderCall`, `RangeBar` | Projection detail |
| `PageHeader` | Overline, title, subtitle and actions on every page |
| `LeagueSwitch` | NFL / NBA with sport glyphs (sidebar, header, Settings) |
| `Button`, `Badge`, `Card`, `Modal`, `Input`, `Combobox`, `EmptyState` | Primitives |
