// src/components/layout/LeagueSwitch.jsx
//
// League segmented control with the sport glyphs. Filters content rather
// than navigating, hence a radiogroup and not links.

import React from "react";
import SportIcon from "../brand/SportIcon.jsx";
import { cn } from "../../utils/cn.js";
import { useLeagues } from "../../hooks/useLeagues.js";


export default function LeagueSwitch({ league, setLeague, compact = false, className }) {
  // From the server's registry (GET /leagues) - adding a league adds a
  // button here without touching this file.
  const { leagues } = useLeagues();
  return (
    <div
      role="radiogroup"
      aria-label="League"
      className={cn("flex gap-0.5 rounded-lg border border-line bg-surface p-0.5", className)}
    >
      {leagues.map(({ id, short_name: label, sport }) => (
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
          <SportIcon sport={sport} league={id} size={compact ? 13 : 15} title="" />
          {label}
        </button>
      ))}
    </div>
  );
}
