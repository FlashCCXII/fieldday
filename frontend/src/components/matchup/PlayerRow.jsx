// src/components/matchup/PlayerRow.jsx
//
// One player in a roster: avatar, name, role ("WR1") and workload. Tapping
// opens the projection overlay. The role is shown because it's what decides
// whether a player is in the default view (and in Top Picks).

import { cn } from "../../utils/cn.js";
import React from "react";
import { ChevronRight } from "lucide-react";
import PlayerAvatar from "../data/PlayerAvatar.jsx";

const INJ = { Out: "Out", Doubtful: "D", Questionable: "Q", "Out last week": "Out wk-1" };
const DOWN = ["Out", "Doubtful", "Out last week"];

export default function PlayerRow({ player, selectedCount, onOpen }) {
  const role = player.position ? `${player.position}${player.depth_rank ?? ""}` : null;
  let meta;
  if (player.usage != null) {
    meta = `${player.usage} ${player.position ? "snaps" : "min"}/game`;
    // A player who has moved carries his old team's workload until he plays
    // for the new one - say whose numbers these are.
    if (player.usage_team && player.usage_team !== player.team_abbr) meta += ` · with ${player.usage_team}`;
  } else if (player.usage_games === 0) {
    meta = "No appearances on record";
  } else {
    meta = `${player.usage_games} recent ${player.usage_games === 1 ? "game" : "games"}`;
  }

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
          <span className="tnum block truncate text-2xs text-subtle">{meta}</span>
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
