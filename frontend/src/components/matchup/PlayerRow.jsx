// src/components/matchup/PlayerRow.jsx
//
// One player in the roster list. Replaces PlayerPropPicker, which expanded
// in-place to show prop chips: clicking now opens the full projection panel
// instead, so the number, the range, the probability and the over/under call
// all arrive together rather than the user seeing a projection here and going
// elsewhere for the rest.

import React from "react";
import { ChevronRight } from "lucide-react";

export default function PlayerRow({ player, selectedCount, onOpen }) {
  return (
    <li className="border-t border-line first:border-t-0">
      <button
        type="button"
        onClick={() => onOpen(player)}
        className="flex w-full items-center gap-3 px-4 py-2.5 text-left transition-colors hover:bg-elevated focus-visible:outline focus-visible:-outline-offset-2 focus-visible:outline-accent"
      >
        {/* Depth rank rather than a jersey number: it's what decides whether
            this player is in the default view, so it should be visible. */}
        <span className="w-4 shrink-0 text-2xs tabular-nums text-subtle">
          {player.depth_rank ?? "—"}
        </span>

        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm text-content">{player.name}</span>
          {player.usage != null ? (
            <span className="tnum block truncate text-2xs text-subtle">
              {player.usage} {player.position ? "snaps" : "min"} / game
              {/* A player who has moved carries his old team's workload until
                  he plays for the new one. Saying whose numbers these are is
                  the difference between useful context and a wrong figure. */}
              {player.usage_team && player.usage_team !== player.team_abbr ? (
                <span className="text-muted"> · with {player.usage_team}</span>
              ) : null}
            </span>
          ) : player.usage_games === 0 ? (
            <span className="block text-2xs text-subtle">no appearances on record</span>
          ) : (
            // Has played, but the workload measure doesn't apply - a kicker
            // takes no offensive snaps. Saying nothing beats saying "0".
            <span className="block text-2xs text-subtle">
              {player.usage_games} recent {player.usage_games === 1 ? "game" : "games"}
            </span>
          )}
        </span>

        {player.position ? (
          <span className="shrink-0 text-2xs font-semibold uppercase text-subtle">
            {player.position}
          </span>
        ) : null}

        {selectedCount ? (
          <span className="shrink-0 rounded-full bg-accent px-1.5 py-0.5 text-2xs font-semibold text-accent-fg">
            {selectedCount}
          </span>
        ) : null}

        <ChevronRight className="h-4 w-4 shrink-0 text-subtle" aria-hidden="true" />
      </button>
    </li>
  );
}
