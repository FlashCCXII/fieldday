// src/components/matchup/PlayerRow.jsx
//
// One player in a roster: avatar, name, position and any injury tag. Tapping
// opens the projection overlay. Same for every sport - no depth numbers.

import { cn } from "../../utils/cn.js";
import React from "react";
import { ChevronRight } from "lucide-react";
import PlayerAvatar from "../data/PlayerAvatar.jsx";

const INJ = { Out: "Out", Doubtful: "D", Questionable: "Q", "Out last week": "Out" };
const DOWN = ["Out", "Doubtful", "Out last week"];

export default function PlayerRow({ player, selectedCount, onOpen }) {
  // Position only - no depth number, no workload. Snaps / minutes / ice time
  // still rank the roster and decide who's in the default view (server-side),
  // but they're inputs, not something to read off a list.
  const role = player.position || null;

  return (
    <li>
      <button
        type="button"
        onClick={() => onOpen(player)}
        className="flex w-full items-center gap-3 px-4 py-2.5 text-left transition-colors hover:bg-elevated focus-visible:outline focus-visible:-outline-offset-2 focus-visible:outline-accent"
      >
        <PlayerAvatar name={player.name} headshotUrl={player.headshot_url} teamColor={player.team_color} size="md" />
        <span className="min-w-0 flex-1">
          <span className="type-title block truncate">{player.name}</span>
        </span>
        {player.injury_status ? (
          <span title={player.injury_status === "Out last week" ? "Out last week; nothing on this week's report clears him yet" : `Injury report: ${player.injury_status}`}
                className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-2xs font-bold uppercase",
                  DOWN.includes(player.injury_status) ? "bg-negative/15 text-negative" : "bg-warning/15 text-warning")}>
            {INJ[player.injury_status] ?? player.injury_status}
          </span>
        ) : null}
        {role ? (
          <span className="shrink-0 rounded-md bg-elevated px-1.5 py-0.5 font-display text-xs font-bold uppercase tracking-wide text-muted">
            {role}
          </span>
        ) : null}
        {selectedCount ? (
          <span className="shrink-0 rounded-full bg-accent px-1.5 py-0.5 text-2xs font-semibold text-accent-fg"
                aria-label={`${selectedCount} in your slip`}>
            {selectedCount}
          </span>
        ) : null}
        <ChevronRight className="h-4 w-4 shrink-0 text-subtle" aria-hidden="true" />
      </button>
    </li>
  );
}
