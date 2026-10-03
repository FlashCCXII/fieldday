// src/components/matchup/GameNav.jsx
//
// Move between this week's games without going back to the list: previous /
// next arrows, a jump-to menu of every game, and (via useGameNav's swipe)
// left/right swipes on touch screens. The bet slip is global and persisted,
// so whatever's been added survives the switch.

import React from "react";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useGameList } from "../../hooks/useGameList.js";

const label = (g) => `${g.away_team_abbr ?? g.away_team_name} @ ${g.home_team_abbr ?? g.home_team_name}`;

export default function GameNav({ league, gameId }) {
  const navigate = useNavigate();
  const { games, idx, prev, next } = useGameList(league, gameId);
  if (games.length < 2 || idx < 0) return null;
  const go = (g) => g && navigate(`/matchups/${league}/${g.game_id}`);
  const btn = "inline-flex h-8 w-8 items-center justify-center rounded-md border border-line text-muted hover:border-line-strong hover:text-content disabled:opacity-30";
  return (
    <div className="flex items-center gap-1.5" data-noswipe>
      <button type="button" className={btn} disabled={!prev} onClick={() => go(prev)}
              aria-label={prev ? `Previous game: ${label(prev)}` : "No previous game"}>
        <ChevronLeft className="h-4 w-4" aria-hidden="true" />
      </button>
      <select
        aria-label="Jump to game"
        value={String(gameId)}
        onChange={(e) => navigate(`/matchups/${league}/${e.target.value}`)}
        className="h-8 min-w-0 max-w-[11rem] rounded-md border border-line bg-canvas px-2 text-xs font-semibold text-content"
      >
        {games.map((g) => <option key={g.game_id} value={String(g.game_id)}>{label(g)}</option>)}
      </select>
      <span className="tnum hidden text-2xs text-subtle sm:inline">{idx + 1}/{games.length}</span>
      <button type="button" className={btn} disabled={!next} onClick={() => go(next)}
              aria-label={next ? `Next game: ${label(next)}` : "No next game"}>
        <ChevronRight className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}
