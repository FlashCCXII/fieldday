// src/components/data/PickCard.jsx
//
// One Top Pick as a card: who, which market, the side and line, and how sure
// the model is. Used by Home (horizontal strip / grid) and Picks (grid), so a
// pick looks the same wherever it appears.

import React from "react";
import { Link } from "react-router-dom";

import PlayerAvatar from "./PlayerAvatar.jsx";
import ProbabilityBar from "./ProbabilityBar.jsx";
import QuickAdd from "./QuickAdd.jsx";
import SportIcon from "../brand/SportIcon.jsx";
import StatStrip from "../picks/StatStrip.jsx";
import AvailabilityTag from "./AvailabilityTag.jsx";
import { tone } from "../../utils/availability.js";
import { selectionFromPick } from "../../utils/quickAdd.js";
import { bookName } from "../../utils/books.js";
import { DIRECTION, DIRECTION_CLASSES, marketLabel, statIcon } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";
import LineGapNotice from "./LineGapNotice.jsx";
import { pickSd } from "../../utils/lineGap.js";


export default function PickCard({ pick, className }) {
  const dir = DIRECTION[pick.direction] || DIRECTION.OVER;
  const DirIcon = dir.icon;
  const StatIcon = statIcon(pick.prop);
  const role = pick.position || null;

  return (
    <Link
      to={`/matchups/${pick.league}/${pick.game_id}?player=${encodeURIComponent(pick.player_id)}&prop=${encodeURIComponent(pick.prop)}`}
      className={cn(
        "group flex flex-col rounded-card border border-line bg-surface p-4 transition-colors",
        "hover:border-line-strong hover:bg-elevated",
        "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent",
        className
      )}
    >
      <div className="flex items-center gap-3">
        <PlayerAvatar name={pick.player_name} headshotUrl={pick.headshot_url} teamColor={pick.team_color} size="md" />
        <div className="min-w-0">
          <p className="type-title truncate group-hover:text-accent-text">{pick.player_name}</p>
          <p className="type-meta">
            {[role, pick.matchup].filter(Boolean).join(" · ")}
          </p>
          {pick.status ? <AvailabilityTag status={pick.status} waiting={tone(pick.status) === "uncertain"} className="mt-1" /> : null}
        </div>
        <QuickAdd selection={selectionFromPick(pick)} label={`${pick.player_name} ${marketLabel(pick.prop)}`} className="ml-auto" />
      </div>

      <p className="mt-3 flex items-center gap-1.5 text-xs text-muted">
        <StatIcon className="h-3.5 w-3.5 text-subtle" aria-hidden="true" />
        {marketLabel(pick.prop)}
        {/* Home mixes sports, so each card says which. */}
        <SportIcon league={pick.league} size={12} title={(pick.league || "").toUpperCase()} className="ml-auto text-subtle" />
      </p>

      {/* Wraps rather than overflowing: at 1280px, with the bet slip rail
          open, a card can be ~160px and "UNDER 249.5 70%" needs ~170. */}
      <div className="mt-1 flex flex-wrap items-end justify-between gap-x-3 gap-y-0.5">
        <span className={cn("inline-flex items-center gap-1 whitespace-nowrap", DIRECTION_CLASSES[pick.direction]?.text)}>
          <DirIcon className="h-4 w-4" aria-hidden="true" />
          <span className="font-display text-stat-md font-bold uppercase">{dir.label}</span>
          <span className="type-stat-md">{pick.line}</span>
        </span>
        <span className="type-stat-md whitespace-nowrap text-content">
          {pick.probability}
          <span className="text-sm text-subtle">%</span>
        </span>
      </div>

      <ProbabilityBar value={pick.probability} direction={pick.direction} className="mt-2.5" />
      {/* Item 25b: the same labelled strip everywhere. No "?" tips inside a link card. */}
      <StatStrip pick={pick} tips={false} showSide={false} showChance={false} className="mt-2" />
      <p className="mt-0.5 text-2xs text-subtle">{pick.line_book ? `${bookName(pick.line_book)} line` : "Our line"}</p>
      {pick.line_book ? <LineGapNotice projected={pick.projected} postedLine={pick.line} sd={pickSd(pick)} compact className="mt-1" /> : null}
    </Link>
  );
}
