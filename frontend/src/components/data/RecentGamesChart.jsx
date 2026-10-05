// src/components/data/RecentGamesChart.jsx
//
// The last N games as bars, oldest -> newest, with the line drawn across.
// The quickest honest answer to "how often does he clear this?".
//
// A bar above the line is drawn in the OVER colour and one below in UNDER:
// that's literally which side of this line the game landed on, so direction
// colour is the right job here (docs/DESIGN-SYSTEM.md, "Colour"). The count
// is stated in words too, so nothing depends on telling the colours apart.

import React from "react";
import { cn } from "../../utils/cn.js";

export default function RecentGamesChart({ games, line, className }) {
  if (!games?.length) return null;
  const ordered = [...games].reverse();       // API sends newest first
  const numericLine = line === "" || line == null || Number.isNaN(Number(line)) ? null : Number(line);
  // Headroom above the tallest bar for its value label, and above the line.
  const top = Math.max(1, Math.max(...ordered.map((g) => g.value)) * 1.18,
                       numericLine != null ? numericLine * 1.2 : 0);
  const over = numericLine == null ? null : ordered.filter((g) => g.value > numericLine).length;
  // Early in a season the window reaches back into last season: those games
  // are drawn lighter and labelled, so they aren't read as this year's form.
  const seasons = ordered.map((g) => g.season).filter((x) => x != null);
  const latestSeason = seasons.length ? Math.max(...seasons) : null;
  const priorCount = latestSeason == null ? 0 : ordered.filter((g) => g.season != null && g.season < latestSeason).length;

  return (
    <div className={className}>
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <p className="type-overline">Last {ordered.length} games</p>
        {over != null ? (
          <p className="tnum text-xs text-muted">
            Over {numericLine} in <span className="font-semibold text-content">{over} of {ordered.length}</span>
          </p>
        ) : null}
      </div>
      <div className="relative">
        <div className="flex h-28 items-end gap-1" role="img"
             aria-label={ordered.map((g) => `${g.opponent ?? ""} ${g.value}`).join(", ")}>
          {ordered.map((g, i) => {
            const cleared = numericLine != null && g.value > numericLine;
            return (
              <div key={`${g.date}-${i}`} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end">
                <span className="tnum mb-0.5 text-[0.625rem] text-muted">{g.value}</span>
                <div
                  className={cn(
                    "w-full max-w-[1.75rem] rounded-t",
                    numericLine == null ? "bg-content/25" : cleared ? "bg-over/70" : "bg-under/60",
                    // Left early (injury etc.) - counted at reduced weight by the model.
                    g.cut_short && "opacity-40 outline-dashed outline-1 outline-content/40",
                    !g.cut_short && latestSeason != null && g.season != null && g.season < latestSeason && "opacity-50"
                  )}
                  style={{ height: `${Math.max(2, (g.value / top) * 100)}%` }}
                  title={`${g.date ?? ""} ${g.is_home ? "vs" : "@"} ${g.opponent ?? ""}: ${g.value}${g.cut_short ? " (left early - counted less)" : ""}`}
                />
              </div>
            );
          })}
        </div>
        {numericLine != null ? (
          <div className="pointer-events-none absolute inset-x-0 border-t border-dashed border-content/60"
               style={{ bottom: `${(numericLine / top) * 7}rem` }} aria-hidden="true" />
        ) : null}
      </div>
      <div className="mt-1 flex gap-1">
        {ordered.map((g, i) => (
          <span key={`${g.date}-l-${i}`} className="min-w-0 flex-1 truncate text-center text-[0.5625rem] text-subtle">
            {g.is_home ? "" : "@"}{g.opponent ?? ""}
          </span>
        ))}
      </div>
      {priorCount ? (
        <p className="mt-1 text-2xs text-subtle">
          Lighter bars: {priorCount} {priorCount === 1 ? "game" : "games"} from the {latestSeason - 1} season
        </p>
      ) : null}
    </div>
  );
}
