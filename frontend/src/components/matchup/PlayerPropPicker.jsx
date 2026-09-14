// src/components/matchup/PlayerPropPicker.jsx
//
// One player in the roster list. Collapsed it's a name and a position; expanded
// it shows every market with that player's projection next to it, so a line can
// be judged without leaving the page.
//
// The projection summary is fetched lazily, only once a player is expanded -
// eagerly loading a summary for every player on both rosters would be ~100
// requests on a screen where the user typically opens three or four.

import React, { useState } from "react";
import { ChevronDown } from "lucide-react";

import Spinner from "../ui/Spinner.jsx";
import { usePlayerSummary } from "../../hooks/useSchedule.js";
import { cn } from "../../utils/cn.js";

export default function PlayerPropPicker({
  player,
  league,
  props: propKeys,
  opponentTeamId,
  isHome,
  selectedProps,
  onToggleProp,
}) {
  const [expanded, setExpanded] = useState(false);

  const summary = usePlayerSummary({
    league,
    playerId: player.id,
    opponentTeamId,
    isHome,
    enabled: expanded,
  });

  const selectedCount = selectedProps.size;
  const panelId = `props-${player.id}`;

  return (
    <li className="border-t border-line first:border-t-0">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        aria-controls={panelId}
        className="flex w-full items-center gap-3 px-4 py-2.5 text-left transition-colors hover:bg-elevated"
      >
        <ChevronDown
          className={cn(
            "h-4 w-4 shrink-0 text-subtle transition-transform",
            expanded && "rotate-180"
          )}
          aria-hidden="true"
        />
        <span className="min-w-0 flex-1 truncate text-sm text-content">{player.name}</span>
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
      </button>

      {expanded ? (
        <div id={panelId} className="px-4 pb-3 pl-11">
          {summary.isLoading ? (
            <Spinner size="sm" label="Loading projections" />
          ) : null}

          {summary.isError ? (
            <p className="mb-2 text-xs text-subtle">
              No projection available — not enough game history. You can still
              track a line.
            </p>
          ) : null}

          <div className="flex flex-wrap gap-1.5">
            {propKeys.map((prop) => {
              const selected = selectedProps.has(prop);
              const projected = summary.data?.[prop];
              return (
                <button
                  key={prop}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onToggleProp(player, prop, projected ?? null)}
                  className={cn(
                    "rounded-md border px-2 py-1 text-2xs font-medium transition-colors",
                    selected
                      ? "border-accent bg-accent/12 text-accent-text"
                      : "border-line bg-canvas text-muted hover:border-line-strong hover:text-content"
                  )}
                >
                  {prop.replace(/_/g, " ")}
                  {projected != null ? (
                    <span className="tnum ml-1 text-subtle">{projected}</span>
                  ) : null}
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </li>
  );
}
