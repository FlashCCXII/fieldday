// src/components/data/GameRow.jsx - the game row (DESIGN.md, "Game row").
//
// One line, the way a sheet prints a fixture: the teams as their badges on a
// phone ("MEM @ DET"), with full names where there's room, then the time, the spread and
// the total in mono, right-aligned in fixed columns so they line up down the
// list. A final shows the score, the winner in bold. Tapping opens the game.
// Used by Home, Games and the team pages, so they can't drift apart.

import React from "react";
import { Link } from "react-router-dom";

import TeamBadge from "./TeamBadge.jsx";
import { formatSpread, gameStatus } from "../../utils/games.js";
import { sheetTime } from "../../utils/sheet.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

function Side({ brand, abbr, name, score, final, won, compact }) {
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      {abbr || brand?.abbr ? <TeamBadge brand={brand} abbr={abbr} size="sm" /> : null}
      {/* The badge is the abbreviation, so a phone shows the name only when there's no badge. */}
      <span className={cn("truncate", abbr || brand?.abbr ? (compact ? "hidden" : "hidden md:inline") : null,
                          final && !won ? "font-medium text-muted" : null)}>
        {name || abbr}
      </span>
      {final ? <span className={cn("font-mono tnum", won ? "font-bold" : "font-normal text-muted")}>{score}</span> : null}
    </span>
  );
}

// `compact`: badges only at every width, for narrow columns (a team page's schedule).
export default function GameRow({ game, league, className, now, withDay = true, compact = false }) {
  const final = game.is_final;
  const status = gameStatus(game, now);
  const when = final ? COPY.sheet.final
    : status === "live" ? COPY.sheet.live
    : status === "pending" ? COPY.sheet.pending
    : sheetTime(game, now, { withDay });
  const total = game.total_line == null ? "" : String(Number(game.total_line));
  return (
    <Link
      to={`/matchups/${league ?? game.league}/${game.game_id}`}
      className={cn("flex min-h-12 items-center justify-between gap-3 py-2.5 pr-1 hover:bg-elevated", className)}
    >
      <span className="type-row flex min-w-0 items-center gap-1.5">
        <Side brand={game.away_brand} abbr={game.away_team_abbr} name={game.away_team_name} score={game.away_score}
              final={final} won={final && game.away_score > game.home_score} compact={compact} />
        <span className="shrink-0 font-normal text-subtle">@</span>
        <Side brand={game.home_brand} abbr={game.home_team_abbr} name={game.home_team_name} score={game.home_score}
              final={final} won={final && game.home_score > game.away_score} compact={compact} />
      </span>
      <span className="grid shrink-0 grid-cols-[4.75rem_4.5rem_2.75rem] gap-x-2 text-right font-mono text-xs tnum text-muted sm:text-[0.8125rem]">
        <span className={cn("truncate", status === "live" && !final && "font-semibold text-accent-text")}>{when}</span>
        <span className="truncate">{final ? "" : formatSpread(game) ?? ""}</span>
        <span>{final ? "" : total}</span>
      </span>
    </Link>
  );
}
