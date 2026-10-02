// src/components/data/GameRow.jsx
//
// One fixture as a compact, low-chrome row: badges, abbreviations, and the
// facts a bettor scans for - kickoff, spread, total. Used by Home and Games, so
// the two can't drift into different ways of showing the same game.

import React from "react";
import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";

import TeamBadge from "./TeamBadge.jsx";
import TeamRecord from "./TeamRecord.jsx";
import { gameMeta } from "../../utils/games.js";
import { cn } from "../../utils/cn.js";

function Side({ brand, abbr, name, score, won, final, record }) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <TeamBadge brand={brand} abbr={abbr} size="sm" />
      {/* min-w-0: a flex child won't shrink below its text without it, so
          "Los Angeles Chargers" pushed out of the row instead of truncating. */}
      <span className={cn("min-w-0 truncate text-sm", final && !won ? "text-muted" : "font-semibold text-content")}>
        <span className="sm:hidden">{abbr ?? name}</span>
        <span className="hidden sm:inline">{name || abbr}</span>
      </span>
      <TeamRecord record={record} />
      {final ? <span className={cn("tnum text-sm", won ? "font-semibold text-content" : "text-muted")}>{score}</span> : null}
    </span>
  );
}

export default function GameRow({ game, league, withDate = false, className }) {
  const final = game.is_final;
  const homeWon = final && game.home_score > game.away_score;
  const awayWon = final && game.away_score > game.home_score;
  return (
    <Link
      to={`/matchups/${league}/${game.game_id}`}
      className={cn(
        "group flex items-center gap-3 px-4 py-3 transition-colors hover:bg-elevated",
        "focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent",
        className
      )}
    >
      <div className="grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 sm:flex sm:gap-3 [&>*]:min-w-0">
        <Side brand={game.away_brand} abbr={game.away_team_abbr} name={game.away_team_name}
              score={game.away_score} won={awayWon} final={final} record={game.away_record} />
        <span className="text-xs text-subtle" aria-label="at">@</span>
        <Side brand={game.home_brand} abbr={game.home_team_abbr} name={game.home_team_name}
              score={game.home_score} won={homeWon} final={final} record={game.home_record} />
      </div>
      <span className="tnum hidden shrink-0 text-xs text-subtle min-[420px]:block">
        {gameMeta(game, { withDate })}
      </span>
      <ChevronRight className="h-4 w-4 shrink-0 text-subtle transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
    </Link>
  );
}
