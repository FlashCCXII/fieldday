// src/design/icons.js
//
// The app's icon vocabulary, in one place. docs/DESIGN-SYSTEM.md, "Icons".
//
// Set: Lucide (already a dependency), outline style, 2px stroke. Sport glyphs
// that Lucide lacks are drawn to the same grid in components/brand/SportIcon.
// Rule of thumb: an icon REPLACES a label only where it reads faster (nav,
// status, direction); stat icons ACCOMPANY their label, because "Receiving
// yards" is not something an icon can say on its own.

import {
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  Ban,
  CalendarDays,
  ChartColumn,
  CircleCheck,
  CircleDot,
  CircleMinus,
  CircleX,
  ClipboardList,
  Clock3,
  Crosshair,
  Flag,
  Flame,
  Footprints,
  Goal,
  Hand,
  Handshake,
  Highlighter,
  History,
  Info,
  MoveRight,
  Newspaper,
  Percent,
  Repeat,
  RotateCcw,
  Send,
  Settings,
  Shield,
  ShieldX,
  Sigma,
  Sparkles,
  Target,
  TrendingUp,
  Trophy,
  UserRound,
  Users,
  WandSparkles,
} from "lucide-react";
import { COPY } from "../copy/index.js";

// --- Navigation -------------------------------------------------------------
// DESIGN.md, "Navigation". `tab` marks the five on the phone's tab bar and the
// desktop masthead (More is the fifth); the rest live under More. `also` lists
// paths a tab owns: the full Top plays list counts as Today.
export const NAV = [
  { to: "/", label: COPY.nav.today, icon: Newspaper, tab: true, also: ["/picks"] },
  { to: "/games", label: COPY.nav.games, icon: CalendarDays, tab: true, also: ["/matchups"] },
  { to: "/hot-cold", label: COPY.nav.hotCold, icon: Flame, tab: true },
  { to: "/playbook", label: COPY.nav.playbook, icon: WandSparkles, tab: true },
  { to: "/my-picks", label: COPY.nav.myPicks, icon: ClipboardList, protected: true },
  { to: "/picks", label: COPY.nav.topPlays, icon: Highlighter },
  { to: "/players", label: COPY.nav.players, icon: UserRound },
  { to: "/teams", label: COPY.nav.teams, icon: Shield },
  { to: "/discover", label: COPY.nav.discover, icon: Sparkles },
  { to: "/community", label: COPY.nav.leaderboard, icon: Trophy, protected: true },
  { to: "/past-weeks", label: COPY.nav.pastWeeks, icon: History },
  { to: "/me", label: COPY.nav.profile, icon: Users, protected: true },
];
export const ABOUT_NAV = { to: "/about", label: COPY.nav.about, icon: Info };
export const SETTINGS_NAV = { to: "/settings", label: COPY.nav.settings, icon: Settings, protected: true };

// --- Pick status ---------------------------------------------------------------
// Outcome colours (positive/negative) are ALWAYS paired with an icon, so won
// and lost never depend on telling green from red.
export const STATUS = {
  PENDING: { label: "Pending", icon: Clock3, tone: "neutral" },
  WON: { label: "Won", icon: CircleCheck, tone: "positive" },
  LOST: { label: "Lost", icon: CircleX, tone: "negative" },
  PUSH: { label: "Push", icon: CircleMinus, tone: "neutral" },
  VOID: { label: "Void", icon: Ban, tone: "neutral" },
};

// --- Direction ----------------------------------------------------------------
export const DIRECTION = {
  OVER: { label: "Over", short: "O", icon: ArrowUp },
  UNDER: { label: "Under", short: "U", icon: ArrowDown },
};

// Direction colour classes, shared by every component that shows a side.
export const DIRECTION_CLASSES = {
  OVER: { text: "text-over", soft: "bg-over/12 text-over", solid: "bg-over text-canvas", border: "border-over/40" },
  UNDER: { text: "text-under", soft: "bg-under/12 text-under", solid: "bg-under text-canvas", border: "border-under/40" },
};

// --- Stat categories ------------------------------------------------------------
// Keyed by the market ids the API uses. Groups share an icon on purpose:
// every receiving market is a hand, every rushing market is footprints, so the
// icon tells you the CATEGORY and the label tells you the market.
const STAT_ICONS = {
  // NFL passing
  PASSING_YARDS: Send, PASSING_TDS: Send, PASS_ATTEMPTS: Send, PASS_COMPLETIONS: Send,
  COMPLETION_PCT: Percent, LONGEST_PASS: MoveRight, INTERCEPTIONS: ShieldX,
  // NFL rushing
  RUSHING_YARDS: Footprints, RUSHING_ATTEMPTS: Footprints, RUSHING_TDS: Footprints,
  LONGEST_RUSH: MoveRight,
  // NFL receiving
  RECEIVING_YARDS: Hand, RECEPTIONS: Hand, TARGETS: Crosshair, RECEIVING_TDS: Hand,
  LONGEST_RECEPTION: MoveRight,
  // NFL composites and scoring
  RUSH_REC_YARDS: Footprints, PASS_RUSH_YARDS: Send, ANYTIME_TD: Flag,
  FANTASY_HALF_PPR: Sparkles, FANTASY_SCORE: Sparkles, FUMBLES_LOST: RotateCcw,
  // Kicking
  FIELD_GOALS_MADE: Goal, FIELD_GOALS_ATTEMPTED: Goal, EXTRA_POINTS_MADE: Goal,
  KICKING_POINTS: Goal,
  // NBA
  PTS: CircleDot, REB: Repeat, AST: Handshake, STL: Hand, BLK: Shield, TOV: RotateCcw,
  "3PM": Target, "3PA": Target, FGM: Target, FGA: Target, FTM: Target, FTA: Target,
  PRA: Sigma, FANTASY: Sparkles,
  // Team markets
  MONEYLINE: Trophy, SPREAD: ArrowLeftRight, COMBINED_SCORE: Sigma, TEAM_POINTS: CircleDot,
};

export function statIcon(prop) {
  return STAT_ICONS[(prop || "").toUpperCase()] || ChartColumn;
}

/** "RECEIVING_YARDS" -> "Receiving yards". Sentence case, per the type rules. */
export function marketLabel(prop) {
  const s = String(prop || "").replace(/_/g, " ").toLowerCase();
  const special = { "fantasy half ppr": "Fantasy (½ PPR)",
                    "rush rec yards": "Rush + rec yards", "pass rush yards": "Pass + rush yards",
                    "3pm": "3-pointers made", "3pa": "3-pointers attempted", pts: "Points",
                    "yards per carry": "Yards per carry", "anytime td": "Anytime TD",
                    pr: "Pts + reb", pa: "Pts + ast", ra: "Reb + ast", stocks: "Steals + blocks",
                    reb: "Rebounds", ast: "Assists", stl: "Steals", blk: "Blocks",
                    tov: "Turnovers", pra: "Pts + reb + ast", fgm: "Field goals made",
                    fga: "Field goals attempted", ftm: "Free throws made", fta: "Free throws attempted",
                    fantasy: "Fantasy score",
                    btts: "Both teams score", rbis: "RBIs", "hits runs rbis": "Hits + runs + RBIs",
                    "batter walks": "Walks", "batter strikeouts": "Strikeouts (batting)",
                    "pitcher strikeouts": "Strikeouts", "pitcher outs": "Outs recorded",
                    "shots on goal": "Shots on goal", "power play goals": "Power-play goals",
                    "power play points": "Power-play points", "time on ice": "Time on ice (min)",
                    "faceoffs won": "Faceoffs won", "goals against": "Goals allowed", saves: "Goalie saves",
                    "fantasy score": "Fantasy (PPR)", "hitter fantasy": "Hitter fantasy score",
                    "pitcher fantasy": "Pitcher fantasy score",
                    "earned runs": "Earned runs allowed", "batters faced": "Batters faced",
                    "pitches thrown": "Pitches thrown", "pitcher strikes": "Strikes thrown",
                    "pitcher balls": "Balls thrown", "plate appearances": "Plate appearances",
                    "walks allowed": "Walks allowed", "hits allowed": "Hits allowed",
                    "goals assists": "Goals + assists", "shots on target": "Shots on target",
                    "passing tds": "Passing TDs", "rushing tds": "Rushing TDs", "receiving tds": "Receiving TDs" };
  if (special[s]) return special[s];
  return s.charAt(0).toUpperCase() + s.slice(1);
}
