// src/pages/DesignSystemPage.jsx
//
// The design system, rendered with the real tokens and components - so it
// can't drift from the app the way a static doc can. Reachable at /design
// (not in the nav). The written rules live in docs/DESIGN-SYSTEM.md.
//
// Swatches read their values from the live CSS variables, and contrast is
// computed in the browser against the current canvas - switch the theme in
// Settings and every number here updates.

import React, { useEffect, useState } from "react";

import PageHeader from "../components/layout/PageHeader.jsx";
import Card, { CardBody } from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import Badge from "../components/ui/Badge.jsx";
import Logo, { LogoMark, Wordmark } from "../components/brand/Logo.jsx";
import SportIcon from "../components/brand/SportIcon.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import PlayerAvatar from "../components/data/PlayerAvatar.jsx";
import StatusBadge from "../components/data/StatusBadge.jsx";
import DirectionTag, { DirectionToggle } from "../components/data/DirectionTag.jsx";
import ProbabilityBar from "../components/data/ProbabilityBar.jsx";
import PickCard from "../components/data/PickCard.jsx";
import { NAV, SETTINGS_NAV, ABOUT_NAV, STATUS, statIcon, marketLabel } from "../design/icons.js";
import { useTheme } from "../contexts/ThemeContext.jsx";

// --- Palette -----------------------------------------------------------------
const GROUPS = [
  {
    job: "Brand",
    rule: "Identity and primary actions. Never means over, under, won or lost.",
    tokens: [
      ["accent", "Buttons, active nav, focus"],
      ["accent-text", "Brand colour used as text"],
      ["brand-bright", "Logo and large marks only"],
      ["blush", "Logo's second pennant"],
    ],
  },
  {
    job: "Direction",
    rule: "Which side of a line. Always paired with an arrow and the word.",
    tokens: [
      ["over", "Over - teal, arrow up"],
      ["under", "Under - orange, arrow down"],
    ],
  },
  {
    job: "Outcome",
    rule: "What happened. Always paired with an icon - never colour alone.",
    tokens: [
      ["positive", "Won, available"],
      ["negative", "Lost, out, errors"],
      ["warning", "Questionable, doubtful"],
    ],
  },
  {
    job: "Ink",
    rule: "Neutrals, tinted faintly toward the brand so greys don't look borrowed.",
    tokens: [
      ["canvas", "Page background"],
      ["surface", "Cards"],
      ["elevated", "Hover, inputs, chips"],
      ["line", "Borders"],
      ["content", "Primary text"],
      ["muted", "Secondary text"],
      ["subtle", "Tertiary text, meta"],
    ],
  },
];

function readToken(name) {
  const raw = getComputedStyle(document.documentElement).getPropertyValue(`--fd-${name}`).trim();
  const [r, g, b] = raw.split(/\s+/).map(Number);
  return Number.isFinite(r) ? [r, g, b] : null;
}

function luminance([r, g, b]) {
  const ch = (v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
}

function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const hex = (rgb) => `#${rgb.map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase()}`;

function Swatch({ name, use, tick }) {
  const [rgb, setRgb] = useState(null);
  const [onCanvas, setOnCanvas] = useState(null);
  useEffect(() => {
    const own = readToken(name);
    const canvas = readToken("canvas");
    setRgb(own);
    setOnCanvas(own && canvas ? contrast(own, canvas) : null);
  }, [name, tick]);

  const isInk = ["canvas", "surface", "elevated", "line"].includes(name);
  return (
    <div className="flex items-center gap-3 rounded-lg border border-line bg-surface p-2.5">
      <span
        className="h-10 w-10 shrink-0 rounded-md ring-1 ring-inset ring-line"
        style={{ backgroundColor: `rgb(var(--fd-${name}))` }}
        aria-hidden="true"
      />
      <div className="min-w-0 flex-1">
        <p className="font-mono text-xs text-content">{name}</p>
        <p className="truncate text-2xs text-subtle">{use}</p>
      </div>
      <div className="tnum text-right text-2xs text-muted">
        <p className="font-mono">{rgb ? hex(rgb) : "—"}</p>
        {onCanvas && !isInk && name !== "canvas" ? (
          <p className={onCanvas >= 4.5 ? "text-positive" : onCanvas >= 3 ? "text-warning" : "text-negative"}>
            {onCanvas.toFixed(1)}:1
          </p>
        ) : null}
      </div>
    </div>
  );
}

// --- Type ---------------------------------------------------------------------
const TYPE_ROLES = [
  ["type-hero", "Hero", "Barlow Condensed 700, uppercase", "Sunday slate"],
  ["type-section", "Section", "Barlow Condensed 700, uppercase", "Top picks"],
  ["type-stat-xl", "Stat XL", "Barlow Condensed 700, tabular", "274.5"],
  ["type-stat-lg", "Stat L", "Barlow Condensed 700, tabular", "68%"],
  ["type-stat-md", "Stat M", "Barlow Condensed 700, tabular", "5.5"],
  ["type-title", "Title", "Inter 600", "Receiving yards"],
  ["type-body", "Body", "Inter 400, muted", "Projects 81.2 against a 10-game average of 74.0."],
  ["type-meta", "Meta", "Inter 500, subtle", "WR1 · KC @ BUF · Sun 8:20 PM"],
  ["type-overline", "Overline", "Inter 600, uppercase, tracked", "Projection summary"],
];

// --- Sample data for the component gallery -------------------------------------
const KC = { abbr: "KC", color: "#E31837", color2: "#FFB81C" };
const BUF = { abbr: "BUF", color: "#00338D", color2: "#C60C30" };
const SAMPLE_PICK = {
  league: "nfl",
  game_id: "sample",
  player_id: "sample",
  player_name: "Sample Receiver",
  position: "WR",
  depth_rank: 1,
  matchup: "KC @ BUF",
  prop: "RECEIVING_YARDS",
  direction: "OVER",
  line: 64.5,
  probability: 61,
  projected: 74.2,
  recent_avg: 70.8,
  team_color: KC.color,
  headshot_url: null,
};

function Section({ id, title, rule, children }) {
  return (
    <section id={id} className="scroll-mt-20 space-y-3">
      <div>
        <h2 className="type-section">{title}</h2>
        {rule ? <p className="type-body mt-1 max-w-2xl text-muted">{rule}</p> : null}
      </div>
      {children}
    </section>
  );
}

export default function DesignSystemPage() {
  const { isDark } = useTheme();
  // Re-read the variables whenever the theme flips.
  const tick = isDark ? "dark" : "light";

  return (
    <div className="space-y-10">
      <PageHeader
        overline="Reference"
        title="Design system"
        subtitle="Tokens and components as they render right now. Rules and rationale: docs/DESIGN-SYSTEM.md."
      />

      <Section id="logo" title="Logo" rule="The pennant-F: a flag on a pole that also reads as an F. Clear space is half the mark's width on every side; smallest use is 16px.">
        <Card>
          <CardBody className="grid gap-6 sm:grid-cols-3">
            <div className="flex flex-col items-start gap-2">
              <Logo size="lg" />
              <p className="type-meta">Lockup - sidebar, splash</p>
            </div>
            <div className="flex flex-col items-start gap-2">
              <div className="flex items-center gap-2">
                <LogoMark size={26} />
                <Wordmark size="sm" showTagline={false} />
              </div>
              <p className="type-meta">Compact - phone header</p>
            </div>
            <div className="flex flex-col items-start gap-2">
              <div className="flex items-end gap-3">
                <LogoMark size={48} />
                <LogoMark size={32} />
                <LogoMark size={16} />
              </div>
              <p className="type-meta">Mark alone - favicon, app icon, 16px minimum</p>
            </div>
          </CardBody>
        </Card>
        <ul className="type-body grid gap-1 text-muted sm:grid-cols-2">
          <li>Do: use the mark on canvas, surface, or ink.</li>
          <li>Don't: recolour it, outline it, or stretch it.</li>
          <li>Do: regenerate PNGs with <code className="font-mono text-xs">npm run icons</code>.</li>
          <li>Don't: put it on the over/under colours or on photos.</li>
        </ul>
      </Section>

      <Section id="colour" title="Colour" rule="Three jobs, never mixed: brand says 'this is Field Day', direction says which side of a line, outcome says what happened. Contrast figures are against the current canvas; AA needs 4.5:1 for text.">
        {GROUPS.map((g) => (
          <div key={g.job} className="space-y-2">
            <p className="type-overline">{g.job}</p>
            <p className="type-meta">{g.rule}</p>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {g.tokens.map(([name, use]) => (
                <Swatch key={name} name={name} use={use} tick={tick} />
              ))}
            </div>
          </div>
        ))}
      </Section>

      <Section id="type" title="Type" rule="Barlow Condensed for things you glance at - headings, lines, percentages. Inter for things you read. Numbers are always tabular so columns line up.">
        <Card>
          <div className="divide-y divide-line">
            {TYPE_ROLES.map(([cls, name, spec, sample]) => (
              <div key={cls} className="grid gap-1 px-5 py-3 sm:grid-cols-[10rem_minmax(0,1fr)] sm:items-baseline">
                <div>
                  <p className="font-mono text-xs text-content">.{cls}</p>
                  <p className="text-2xs text-subtle">{name} · {spec}</p>
                </div>
                <p className={`${cls} truncate`}>{sample}</p>
              </div>
            ))}
          </div>
        </Card>
      </Section>

      <Section id="icons" title="Icons" rule="Lucide, outline, 2px stroke; sport glyphs drawn to the same grid. Icons replace words only in nav, status and direction - stat icons sit beside their label, never instead of it.">
        <Card>
          <CardBody className="space-y-5">
            <div>
              <p className="type-overline mb-2">Navigation</p>
              <div className="flex flex-wrap gap-4">
                {[...NAV, SETTINGS_NAV, ABOUT_NAV].map(({ to, label, icon: Icon }) => (
                  <span key={to} className="inline-flex items-center gap-1.5 text-sm text-muted">
                    <Icon className="h-[1.125rem] w-[1.125rem]" aria-hidden="true" /> {label}
                  </span>
                ))}
              </div>
            </div>
            <div>
              <p className="type-overline mb-2">Sport</p>
              <div className="flex gap-4 text-sm text-muted">
                <span className="inline-flex items-center gap-1.5"><SportIcon league="nfl" size={18} /> NFL</span>
                <span className="inline-flex items-center gap-1.5"><SportIcon league="nba" size={18} /> NBA</span>
              </div>
            </div>
            <div>
              <p className="type-overline mb-2">Bet status</p>
              <div className="flex flex-wrap gap-2">
                {Object.keys(STATUS).map((s) => <StatusBadge key={s} status={s} />)}
              </div>
            </div>
            <div>
              <p className="type-overline mb-2">Stat categories</p>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
                {["PASSING_YARDS", "RUSHING_YARDS", "RECEIVING_YARDS", "TARGETS", "ANYTIME_TD",
                  "INTERCEPTIONS", "KICKING_POINTS", "PTS", "REB", "AST", "3PM", "BLK", "PRA",
                  "SPREAD", "MONEYLINE", "COMBINED_SCORE"].map((p) => {
                  const Icon = statIcon(p);
                  return (
                    <span key={p} className="inline-flex items-center gap-1.5 text-xs text-muted">
                      <Icon className="h-3.5 w-3.5 text-subtle" aria-hidden="true" /> {marketLabel(p)}
                    </span>
                  );
                })}
              </div>
            </div>
          </CardBody>
        </Card>
      </Section>

      <Section id="components" title="Components" rule="Screens are built from these; a screen that needs a new look for an existing idea should change the component, not restyle it locally.">
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardBody className="space-y-4">
              <p className="type-overline">Direction</p>
              <div className="flex flex-wrap items-center gap-2">
                <DirectionTag direction="OVER" line={64.5} />
                <DirectionTag direction="UNDER" line={1.5} />
                <DirectionTag direction="OVER" line={24.5} probability={58} size="lg" short={false} />
              </div>
              <DirectionToggle value="OVER" onChange={() => {}} />
              <div className="space-y-2">
                <ProbabilityBar value={64} direction="OVER" />
                <ProbabilityBar value={55} direction="UNDER" />
              </div>
            </CardBody>
          </Card>
          <Card>
            <CardBody className="space-y-4">
              <p className="type-overline">Actions and badges</p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm">Primary</Button>
                <Button size="sm" variant="secondary">Secondary</Button>
                <Button size="sm" variant="ghost">Ghost</Button>
                <Button size="sm" variant="danger">Danger</Button>
              </div>
              <div className="flex flex-wrap gap-2">
                <Badge>Neutral</Badge>
                <Badge tone="accent">Accent</Badge>
                <Badge tone="positive">Positive</Badge>
                <Badge tone="warning">Warning</Badge>
                <Badge tone="negative">Negative</Badge>
              </div>
            </CardBody>
          </Card>
          <PickCard pick={SAMPLE_PICK} />
          <Card>
            <CardBody className="space-y-4">
              <p className="type-overline">Imagery (originals)</p>
              <div className="flex items-center gap-3">
                <TeamBadge brand={KC} size="lg" />
                <TeamBadge brand={BUF} size="md" />
                <TeamBadge brand={KC} size="sm" />
                <TeamBadge abbr="LAL" size="sm" />
              </div>
              <div className="flex items-center gap-3">
                <PlayerAvatar name="Sample Receiver" teamColor={KC.color} size="lg" />
                <PlayerAvatar name="Another Player" teamColor={BUF.color} size="md" />
                <PlayerAvatar name="No Team" size="sm" />
              </div>
              <p className="type-meta">
                Real logos and headshots replace these only when the server sends image URLs
                (SHOW_TEAM_LOGOS / SHOW_PLAYER_HEADSHOTS). Off by default - see the licensing
                notes in the design doc.
              </p>
            </CardBody>
          </Card>
        </div>
      </Section>

      <Section id="layout" title="Layout" rule="One shell, three widths.">
        <Card>
          <div className="divide-y divide-line text-sm">
            {[
              ["Phone  < 1024px", "Header with league switch, bottom tab bar, slip as a bar that opens a sheet."],
              ["Desktop  1024–1279px", "Left sidebar nav; slip floats bottom-right and opens a sheet."],
              ["Wide  ≥ 1280px", "Sidebar + content + always-open bet slip rail."],
            ].map(([k, v]) => (
              <div key={k} className="grid gap-1 px-5 py-3 sm:grid-cols-[12rem_minmax(0,1fr)]">
                <p className="tnum font-medium text-content">{k}</p>
                <p className="text-muted">{v}</p>
              </div>
            ))}
          </div>
        </Card>
      </Section>
    </div>
  );
}
