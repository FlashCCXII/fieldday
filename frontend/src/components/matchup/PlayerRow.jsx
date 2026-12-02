// src/components/matchup/PlayerRow.jsx
//
// One player in a roster, as a sheet row: position in agate, the name, any
// injury status in pen, and how many of his picks are on your slip. Tapping
// opens the projection view. Same for every sport, no depth numbers: snaps,
// minutes and ice time rank the roster server-side, but they're inputs, not
// something to read off a list.

import React from "react";
import { ChevronRight } from "lucide-react";
import AvailabilityTag from "../data/AvailabilityTag.jsx";
import { COPY } from "../../copy/index.js";

export default function PlayerRow({ player, selectedCount, onOpen }) {
  const status = player.injury_status === "Out last week" ? "Out" : player.injury_status;
  return (
    <li>
      <button type="button" onClick={() => onOpen(player)}
              className="flex min-h-12 w-full items-center gap-3 py-2 pr-1 text-left hover:bg-elevated">
        <span className="type-agate w-8 shrink-0">{player.position || ""}</span>
        <span className="type-row min-w-0 flex-1 truncate">{player.name}</span>
        {status ? <AvailabilityTag status={status} /> : null}
        {selectedCount ? (
          <span className="shrink-0 rounded-sm bg-content px-1.5 font-mono text-xs font-semibold text-canvas"
                aria-label={COPY.game.onSlip(selectedCount)}>
            {selectedCount}
          </span>
        ) : null}
        <ChevronRight className="h-4 w-4 shrink-0 text-subtle" strokeWidth={1.75} aria-hidden="true" />
      </button>
    </li>
  );
}
