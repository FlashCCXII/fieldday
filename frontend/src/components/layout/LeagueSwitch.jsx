// src/components/layout/LeagueSwitch.jsx
//
// NFL / NBA segmented control with the sport glyphs. Filters content rather
// than navigating, hence a radiogroup and not links.

import React from "react";
import SportIcon from "../brand/SportIcon.jsx";
import { cn } from "../../utils/cn.js";

const LEAGUES = [
  { id: "nfl", label: "NFL" },
  { id: "nba", label: "NBA" },
];

export default function LeagueSwitch({ league, setLeague, compact = false, className }) {
  return (
    <div
      role="radiogroup"
      aria-label="League"
      className={cn("flex gap-0.5 rounded-lg border border-line bg-surface p-0.5", className)}
    >
      {LEAGUES.map(({ id, label }) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={league === id}
          onClick={() => setLeague(id)}
          className={cn(
            "inline-flex flex-1 items-center justify-center gap-1.5 rounded-md font-semibold transition-colors",
            compact ? "px-2.5 py-1 text-xs" : "px-3 py-1.5 text-sm",
            league === id ? "bg-accent text-accent-fg" : "text-muted hover:bg-elevated hover:text-content"
          )}
        >
          <SportIcon league={id} size={compact ? 13 : 15} title="" />
          {label}
        </button>
      ))}
    </div>
  );
}
