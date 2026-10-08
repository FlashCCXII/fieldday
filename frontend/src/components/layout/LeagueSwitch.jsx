// src/components/layout/LeagueSwitch.jsx
//
// League segmented control with the sport glyphs. Filters content rather
// than navigating, hence a radiogroup and not links.

import React from "react";
import SportIcon from "../brand/SportIcon.jsx";
import { cn } from "../../utils/cn.js";
import { useLeagues } from "../../hooks/useLeagues.js";


export default function LeagueSwitch({ league, setLeague, compact = false, inline = false, className }) {
  // From the server's registry (GET /leagues) - adding a league adds a
  // button here without touching this file.
  const { leagues } = useLeagues();

  // More leagues than fit a phone header as buttons: a native select, which
  // stays usable at any count (six are planned). Measured on the live site:
  // three buttons already fill the compact slot.
  // `inline`: a scrolling row of every league (the sport tabs), never a select.
  if (compact && !inline && leagues.length > 3) {
    return (
      <label className={cn("relative inline-flex items-center", className)}>
        <span className="sr-only">League</span>
        <SportIcon sport={leagues.find((l) => l.id === league)?.sport} league={league} size={13} title=""
                   className="pointer-events-none absolute left-2 text-muted" />
        <select value={league} onChange={(e) => setLeague(e.target.value)}
                className="appearance-none rounded-lg border border-line bg-surface py-1 pl-7 pr-6 text-xs font-semibold text-content focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          {leagues.map(({ id, short_name: label }) => <option key={id} value={id}>{label}</option>)}
        </select>
        <span className="pointer-events-none absolute right-2 text-[0.625rem] text-muted" aria-hidden="true">▾</span>
      </label>
    );
  }

  // Sidebar: a grid, three to a row, so a fourth league starts a new row
  // instead of pushing the last button out of the box (which "CFB" did at
  // 240px - three buttons needed 226px of a 205px row).
  const cols = Math.min(leagues.length, 3);
  return (
    <div
      role="radiogroup"
      aria-label="League"
      className={cn(
        compact ? "flex" : "grid",
        "gap-0.5 rounded-lg border border-line bg-surface p-0.5",
        className
      )}
      style={compact ? undefined : { gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}
    >
      {leagues.map(({ id, short_name: label, sport }) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={league === id}
          onClick={() => setLeague(id)}
          className={cn(
            "inline-flex min-w-0 flex-1 items-center justify-center gap-1 rounded-md font-semibold transition-colors",
            compact ? "px-2 py-1 text-xs" : "px-1.5 py-1.5 text-sm",
            league === id ? "bg-accent text-accent-fg" : "text-muted hover:bg-elevated hover:text-content"
          )}
        >
          <SportIcon sport={sport} league={id} size={compact ? 13 : 14} title="" className="shrink-0" />
          <span className="truncate">{label}</span>
        </button>
      ))}
    </div>
  );
}
