# Field Day design: The Sheet

Chosen 2 Dec 2026 (audit Phase 3) and built in Phase 4. Every UI change
follows this file. docs/DESIGN-SYSTEM.md describes the old UI and is kept for
history only; the old /design reference page was retired with it.

## The idea

Walk into a Las Vegas sportsbook and you're handed the sheet: a printed grid of
teams and lines that regulars mark up with a pen before they look at a screen.
Field Day is the sheet with the homework done. Rows are dense and ruled, ink on
paper, and the plays the model likes are already marked in highlighter. Hot &
Cold reads like a racing form: every player carries his last 10 against the line.

**The one rule.** The highlighter means one thing: a top play, a pick the model
features. It is the only fill color on any row and the only yellow on any
screen, so it pulls the eye to the top plays first. Never use it for
decoration, buttons, links, selection, hover or "new". If everything is
highlighted, nothing is.

Other color is pen work, written on the sheet rather than filled in: green and
red for over and under (and for won and lost), orange and blue for hot and
cold, and each team's own color in its badge.

## Principles

1. **Data is the design.** Tables and numbers are the best-made part of every
   page. Tabular figures everywhere digits line up.
2. **Quiet page, one mark.** Ink, paper, hairline rules. Color is reserved: the
   highlighter for top plays, pens for direction, results and form, and team
   colors in team badges.
3. **Find a top play in under 10 seconds.** Every page that can show a top play
   shows the marked rows before anything else.
4. **Same parts everywhere.** A play row, a game row and a form line look and
   behave the same on every page.
5. **Motion shows what changed** (a line moving, a pick settling, a filter
   applying) and nothing else.
6. **Mobile first.** Designed at 375px, then widened.

## Color

Tokens keep the existing names (`--fd-*`, RGB triplets in
`frontend/src/styles/globals.css`, Tailwind names in `tailwind.config.js`), so
classes don't change. Contrast is WCAG 2.1, measured on Page.

| Token | Role | Day (light) | Night (dark) | Text contrast, day / night |
|---|---|---|---|---|
| `canvas` | Page | `#F6F6F3` Sheet | `#131418` Carbon | |
| `surface` | Paper: sheets, menus, the slip | `#FCFCFA` | `#1A1B20` | |
| `elevated` | Pressed or hovered row, column heads | `#ECECE7` | `#24262C` | |
| `line` | Hairline rule between rows | `#D6D7D2` | `#34363D` | decorative only |
| `line-strong` | The heavy rule under a section head | `#14161A` | `#ECEBE6` | |
| `content` | Ink: text | `#14161A` | `#ECEBE6` | 16.7 / 15.4 |
| `muted` | Secondary text | `#474B54` | `#B4B6BC` | 8.1 / 9.1 |
| `subtle` | Meta, column heads, timestamps | `#61656E` | `#9295A0` | 5.4 / 6.2 |
| `accent` | Rule Blue: links, selected tab, focus, row numbers | `#2F55C8` | `#8AA6F2` | 6.0 / 7.7 |
| `highlight` (new) | The highlighter band | `#F5E04A` | `#F5E04A` | ink on it 13.5 |
| `positive` | Pen Green: hit, won | `#1F7A4D` | `#5CC28B` | 4.9 / 8.4 |
| `negative` | Pen Red: miss, lost | `#B42338` | `#F47C8A` | 6.0 / 7.1 |
| `over` | Over (Pen Green) | `#1F7A4D` | `#5CC28B` | 4.9 / 8.4 |
| `under` | Under (Pen Red) | `#B42338` | `#F47C8A` | 6.0 / 7.1 |
| `hot` | Hot form | `#C2410C` | `#FB923C` | 4.8 / 8.1 |
| `cold` | Cold form | `#0369A1` | `#38BDF8` | 5.5 / 8.6 |
| `warning` | Cautions: line gap, Questionable | `#8A5300` | `#E3A64F` | 5.9 / 8.6 |

Rules:
- **Text on the highlighter is always Ink `#14161A`, in both modes.** Secondary
  text on it is `#474B54` (6.5:1), and the row number on it is `#1E3E9E` (7.0:1).
- **A marked row never relies on yellow alone.** The band is 1.24:1 against the
  page. Marked rows also get the Rule Blue number and bold figures.
- **Pen colors go on Page or Paper only.** Pen Green on `elevated` is 4.49:1.
  On the highlighter, over and under use the deep pens: `#17603C` (5.6:1) and
  `#9A1D2F` (6.0:1), in both modes.
- **Over is green and under is red, and always written out:** "Over 44.5",
  "Under 1.5" (Daniel, 2 Dec: not `o44.5`). The word means color is never the
  only cue.
- **Won and lost use the same pens** but always come with a check or a cross
  and the word, so a winning under never reads as a loss.
- **Hot is orange and cold is blue.** Each has its icon (flame, snowflake) and
  word. Hot is kept apart from the highlighter yellow and cold from Rule Blue.
- **Team badges keep their team colors.** The text is white or Ink, whichever
  contrasts more. If neither reaches 4.5:1 (Panthers blue is 4.0 and 4.5), the
  fill is darkened until white does. A white or black badge gets a hairline
  edge so it doesn't vanish into the page.
- **No gradients, glows, blurs or tinted cards.**
- **The logo mark prints in Ink**, one color like a sheet's masthead (Daniel
  chose it over a highlighter-pennant version, 2 Dec). The magenta retires.

## Type

Two families, clearly different:
- **Archivo** (variable: width 62 to 125, weight 100 to 900). It's narrow in
  rows and tables, so a stat and its label fit side by side on a phone, and
  expanded and black for page titles.
- **IBM Plex Mono** for the numbers people bet on: lines, our numbers,
  chances, counts and times. That's the printed-sheet feel, with tabular
  figures built in.

| Token | Face | Phone | Desktop | Use |
|---|---|---|---|---|
| `type-title` | Archivo 900, width 125, -0.015em | 28/30 | 40/42 | Page title ("Today's Sheet") |
| `type-section` | Archivo 800, width 112 | 18/22 | 22/26 | Section head ("Top Plays") |
| `type-row` | Archivo 700, width 90 | 15/20 | 16/22 | Player or game in a row |
| `type-body` | Archivo 400, width 100 | 15/22 | 16/24 | Sentences, explanations |
| `type-table` | Archivo 400, width 90 | 13/18 | 14/20 | Market and team under a name |
| `type-figure` | Plex Mono 600 | 14/18 | 15/20 | Lines, ours, chance in a row |
| `type-agate` | Plex Mono 400 | 12/16 | 12/16 | Counts, times, column heads |
| `type-stat` | Plex Mono 600 | 28/30 | 36/38 | The big number on a detail page |

Rules:
- **Feature names are proper nouns, in title case wherever they appear**,
  mid-sentence too (Daniel, 2 Dec): Today's Sheet, Top Plays, Play of the Day,
  Hot & Cold, Past Weeks, My Picks, Playbook, Pick Slip, Team Props, Game
  Radar, Discover, Popular Picks, Top Pickers, Leaderboard.
- **Page titles and section heads are title case** ("Top Plays in This Game",
  "Waiting on News").
- **Everything else is sentence case:** sentences, buttons ("Add to slip"),
  filters, notes, statuses ("Waiting on news" as a player's status). No
  all-caps labels and no tracked-out caps above headings.
- **Headings get `text-wrap: balance`.** Running text stays under about 65
  characters.
- **Number formats:**
  - Lines: "Over 44.5", "Under 1.5", written out.
  - Projected (our number): one decimal (`59.4`), two under 3 (`0.82`).
    The column and the stat strip both say "Projected" (Daniel, 2 Dec: the
    word bettors know from the apps).
  - Chance: `76%`.
  - Spreads: `DET −7.5`, with a real minus sign.
  - Totals: `216.5`.
  - Times in the viewer's zone (`7:00p`).
- **No middle-dot separators.** Use space, a line break or a column.

## Space, rules, shape

- **Spacing scale (px):** 4, 8, 12, 16, 24, 32, 48, 64. Side gutter 16 on
  phones, 24 on tablets and up. Content max width 1120.
- **Rows:** 8 to 10 vertical padding, minimum 48 tall (tap target at least
  44). A 1px `line` hairline between rows. A section opens with its head over
  a 1.5px `line-strong` rule.
- **Shape:** the sheet is square. Rows and sections have no radius.
  - Buttons and inputs: 4.
  - Bottom sheets on phones: 12, top corners only.
  - The highlighter's irregular radius is the only soft shape.
- **Elevation:** none on the page. Only overlays (menus, bottom sheets, toasts)
  get one shadow: `0 8px 24px` at 14% ink (day) or 50% black (night).

## Motion and haptics

| What | How | Time |
|---|---|---|
| Highlighter | Sweeps left to right behind a play when the page first shows it or when it newly qualifies. Staggered 120 ms down the list. Once, never loops. | 340 ms, `cubic-bezier(.3,.7,.3,1)` |
| A number changed (line moved, chance moved, result in) | Pen correction: the old value is struck through, then the new one appears beside it and the old one fades. | 400 ms |
| Row expands (why, form, add to slip) | Height and opacity. | 200 ms ease-out |
| Filter or sport switch | The list cross-fades. Nothing slides. | 120 ms |
| Added to slip | The row number gets a pen tick, plus a haptic tick (`navigator.vibrate(10)`) where supported. | 150 ms |

Reduce Motion turns every animation into an instant change. The band is
there, and the new number is shown. There's no fade-in on page sections and no
hover effects on rows beyond the `elevated` fill.

## Components

**Masthead.** Field Day mark (Ink), the date, and the freshness stamp
("Updated 4 min ago", from the response's `computed_at` or `X-Computed-At`). No
late-results note (Daniel, 2 Dec).

**Section tabs** (sports). Text tabs, with a count where it helps ("NBA 12").
The selected tab is Ink bold with a 3px Rule Blue underline. They scroll
sideways on phones. No pills.

**Section head.** `type-section` on the left, an agate count or note on the
right ("3 marked", "last 10 vs the line"), and the heavy rule under it.

**Play row** (the core part, used on every page that lists picks):
```
[no.] Player (type-row)                         [projected]  [chance]
      [TEAM] Over 4.5 rebounds, vs OPP               type-figure, right-aligned
```
- The pick is written out under the name, the side in its pen.
- No. is the play's rank on the list, in Rule Blue mono.
- Marked (a top play): the highlighter band behind the whole row, bold
  figures, and the deep-blue number.
- Tap to expand in place:
  - the form line;
  - "Why": the projection breakdown in one or two sentences;
  - the posted line's book;
  - any caution;
  - Add to slip.
**Play of the Day.** Its own card at the top of Home, the one boxed thing on
the sheet (Daniel, 2 Dec: it should stand out, not hide in the list):
- a 1.5px Ink border on Paper, 4 radius;
- the player's name in highlighter (it is the day's top play);
- the pick written out, the team and opponent, and the chance in `type-stat`;
- averaging, projected and whose line in agate;
- Add to slip (or the result once settled, with its check or cross);
- "How it's picked" opens the rules and the past record.
It isn't repeated in the Top Plays list.

**Form line** (Hot & Cold). The player, his team, the market and line, and
"9 of 10". Under it, 10 marks in mono, oldest first. A filled dot `●` is a
game over the line and an open dot `○` a game under it. The marks take the
row's temperature, orange for hot and blue for cold, so a cold streak never
looks like a run of losses. A row shows our chance only where we have a
projection.

**Game row.** "MEM @ DET", the time, the spread and the total in mono,
right-aligned. Tapping opens the game page. On the game page, team props are a
visible section ("Team Props") next to the players, not a button.

**Tables wider than a phone.** The first column (player) is frozen, and the
rest scroll sideways inside their own container. Never the page.

**Filters.**
- Over and under: a segmented control with three text boxes (Both, Overs,
  Unders), 4 radius, the selected box filled Ink.
- Market filters: the same text tabs as sports.
- Sorting: a column head is a button, and the sorted head carries a small
  caret.

**Buttons.**
- Primary: Ink fill with Page-colored text.
- Secondary: a 1px Ink outline.
- Text links: Rule Blue.
- One primary action per screen. Labels say exactly what happens ("Add to
  slip", "Build my slip"), with no arrow tacked on.

**Results** (My Picks, Past Weeks):
- Won: a Pen Green check.
- Lost: a Pen Red cross.
- Push or void: an Ink dash.
- Pending: the word "Pending" in `subtle`.
- Every mark has a word next to it. A sheet of settled picks reads like a
  marked-up sheet.

**Cautions.** A `warning` color label with an exclamation mark and a short
sentence: "Big gap from the posted line. Check the news." Never a full-width
colored box.

**Slip** (Playbook and picks you're building). A Paper sheet that docks to the
bottom on phones and to the side on desktop. The legs are play rows, and the
total chance is in `type-stat`.

**Navigation.**
- Phone: the standard bottom tab bar, five tabs with an icon and a label:
  Today, Games, Hot & Cold, Playbook, More. Today is Home, and the full Top
  plays list counts as Today. The tab bar sits above the safe area, and the
  selected tab is Ink with a Rule Blue bar on top.
- Desktop: the same five as text links in the masthead, which stays on
  screen as you scroll.
- More: My Picks, Top Plays, Players, Teams, Discover (Popular Picks and the
  Leaderboard), Community (find people, Following), Past Weeks, About,
  Settings.
- Icons are lucide at 1.75 stroke, always with a label.

**Empty states and errors.** One plain sentence saying what's missing and what
to do next ("No NBA games today. The next slate is Friday."). Errors say what
went wrong and how to fix it. No illustrations.

## Pages

- **Home, "Today's Sheet":**
  - the masthead;
  - sport tabs;
  - Play of the Day, its own card;
  - Top Plays (the marked rows: 8, then "See all");
  - Form (the top Hot & Cold lines);
  - today's Games;
  - Your picks, for signed-in users only, after the games.
- **Top Plays:** every featured pick, with filters, under a head per game
  day (posted lines first within a day). Every row is a top play, so every
  row is marked: the yellow means the same thing on every page. The list is
  held to a readable width (about 768px) on desktop.
- **Games:** grouped by day under section heads (the rows then show the time
  only), with the round in each league's own word ("Week 13", "Matchweek
  15", "Matchday 6"). Out of season: "Offseason" and when it's back.
- **Game page:** the score line (both teams, records, the time, the posted
  spread and total), then this game's Top Plays and Team Props (side by
  side on desktop), then both rosters.
  - Team Props is a table: each team's points, the winner, the margin and the
    total, ours next to the posted line. A row opens the team view (chances,
    every team market, Add to slip).
  - Roster rows: position in agate, the name, any injury status in pen.
- **Hot & Cold:** its own tab. Form lines grouped by sport, with the
  hot/cold toggle and last 10 or 5.
- **Players:** search first (a 16px field, filters once you search). With no
  search, "Tonight's Players": who plays soonest, each player's best play as
  a marked row. Search results are rows: position, name, team badge and
  league, status. Alphabetical rosters live on the team and game pages.
- **Discover:** two tabs. Popular Picks (the crowd's picks with our chance
  beside each) and Leaderboard (This Week's Leaders and On Fire side by side,
  then Top Pickers with their recent slips, results as a check or cross with
  the word). Signed out, the Leaderboard says why and offers Sign in.
- **Past Weeks:** the track record as a results sheet, with every number
  carrying its sample size. The week's record leads in `type-stat` ("25 of
  33") with the percentage in words; each game is a section (the score in
  mono), each player a row with a check, cross or dash per market, opening to
  projected, had, line and our side.

## Accessibility

- WCAG AA for all text.
- Visible keyboard focus on everything: a 2px Rule Blue ring with a 2px
  offset.
- Tap targets at least 44px.
- Every icon has a label, and every chart or form line has an `aria-label`
  ("Over in 9 of his last 10").
- Marked rows announce "Top play".
- Works at 320px wide with no horizontal page scroll.
- Reduce Motion is respected.

## Don't

- Highlight anything that isn't a top play.
- Add a second accent color, a gradient, glow or glassmorphism. Team colors
  stay inside team badges, never on rows or cards.
- Use grids of identical rounded cards. The unit is the row.
- Put the same radius and shadow on everything. The page is flat paper.
- Use all-caps labels, numbered "01 / 02" markers, middle dots, or arrows on
  buttons.
- Animate sections in on scroll, or put hover effects on rows beyond the fill.
- Use marketing copy. Write like a sharp sports writer talking to a bettor.
  All UI text goes through `frontend/src/copy/index.js` and its lint.

## Implementation notes

- **Fonts are self-hosted with Fontsource:** `@fontsource-variable/archivo`
  (the width axis) and `@fontsource/ibm-plex-mono` (approved 2 Dec). Inter and
  Barlow are removed once nothing uses them.
- **Tokens:** redefine the `--fd-*` values for both modes, add
  `--fd-highlight`, `--fd-hot`, `--fd-cold` and the deep pens for the
  highlighter, and retire `brand-bright` and `blush` as their uses are
  replaced. `over` and `under` stay as names, now on the pens.
- **Order:** Home and the play row first, then Top Plays, Games and the game
  page, Hot & Cold, Playbook, then the rest.
