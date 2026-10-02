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
import { formatSpread, formatStart, formatTotal, gameStatus } from "../../utils/games.js";
import { cn } from "../../utils/cn.js";

// Away on the first line, home on the second - the sportsbook layout. Each
// line is badge, name (truncates), record, score; it never fights the kickoff
// / spread column for width, which is what broke the one-line version once
// records were added (team names squeezed to nothing, records overlapping).
function Side({ brand, abbr, name, score, won, final, record, home }) {
  return (
    <div className="flex min-w-0 items-center gap-2">
      <TeamBadge brand={brand} abbr={abbr} size="sm" />
      <span className={cn("min-w-0 truncate text-sm", final && !won ? "text-muted" : "font-semibold text-content")}>
        {home ? <span className="mr-1 font-normal text-subtle">@</span> : null}
        <span className="sm:hidden">{abbr ?? name}</span>
        <span className="hidden sm:inline">{name || abbr}</span>
      </span>
      <TeamRecord record={record} />
      {final ? (
        <span className={cn("tnum ml-auto pl-2 text-sm", won ? "font-semibold text-content" : "text-muted")}>{score}</span>
      ) : null}
    </div>
  );
}

export default function GameRow({ game, league, withDate = false, className }) {
  const final = game.is_final;
  const homeWon = final && game.home_score > game.away_score;
  const awayWon = final && game.away_score > game.home_score;
  const status = gameStatus(game);
  const when = final ? "Final"
    : status === "live" ? "Live"
    : status === "pending" ? "Result pending"
    : formatStart(game, withDate);
  const lines = [formatSpread(game), formatTotal(game)].filter(Boolean).join(" · ");
  return (
    <Link
      to={`/matchups/${league}/${game.game_id}`}
      className={cn(
        "group flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-elevated",
        "focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent",
        className
      )}
    >
      <div className="min-w-0 flex-1 space-y-1.5">
        <Side brand={game.away_brand} abbr={game.away_team_abbr} name={game.away_team_name}
              score={game.away_score} won={awayWon} final={final} record={game.away_record} />
        <Side brand={game.home_brand} abbr={game.home_team_abbr} name={game.home_team_name}
              score={game.home_score} won={homeWon} final={final} record={game.home_record} home />
      </div>
      <div className="tnum min-w-0 max-w-[45%] shrink-0 text-right text-xs text-subtle">
        <p className={cn("truncate", status === "live" && "font-semibold text-accent-text")}>{when}</p>
        {!final && lines ? <p className="truncate">{lines}</p> : null}
      </div>
      <ChevronRight className="h-4 w-4 shrink-0 text-subtle transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
    </Link>
  );
}
