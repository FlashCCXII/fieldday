// src/hooks/useSchedule.js
//
// Backs the matchup-first selection flow. Home/away and both teams come from
// the schedule the backend already ingests, so the user never types a team name
// or has to remember who's hosting.

import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useLeagueMeta } from "./useLeagues.js";

export function useSchedule(league, days = 8) {
  // League-generic leagues (CFB) have their own route; NFL/NBA keep /schedule.
  const { isGameLines } = useLeagueMeta(league);
  return useQuery({
    enabled: Boolean(league),
    queryKey: ["schedule", league, days, isGameLines],
    queryFn: () =>
      api.get(isGameLines ? `/leagues/${league}/schedule?days=${days}` : `/schedule?league=${league}&days=${days}`),
    // Fixtures move rarely; refetching on every mount would be noise.
    staleTime: 10 * 60 * 1000,
  });
}

export function useMatchupRoster(league, gameId) {
  return useQuery({
    enabled: Boolean(league && gameId),
    queryKey: ["matchup-roster", league, gameId],
    queryFn: () => api.get(`/matchups/${gameId}/roster?league=${league}`),
    staleTime: 30 * 60 * 1000,
  });
}

/**
 * All of one player's projections for this matchup in a single request.
 *
 * The roster screen needs a number next to every market so the user can judge a
 * line without leaving the page. Fetching each prop separately would be a dozen
 * requests per player; the summary endpoint returns them together, and it's
 * only fired when a player is actually expanded.
 */
export function usePlayerSummary({ league, playerId, opponentTeamId, isHome, enabled }) {
  const endpoint = league === "nba" ? "/projections/summary" : "/nfl/projections/summary/player";

  return useQuery({
    enabled: Boolean(enabled && playerId && opponentTeamId != null),
    queryKey: ["player-summary", league, playerId, opponentTeamId, isHome],
    queryFn: () =>
      api.get(
        `${endpoint}?player_id=${encodeURIComponent(playerId)}` +
          `&opponent_team_id=${opponentTeamId}&is_home=${isHome}`
      ),
    staleTime: 10 * 60 * 1000,
    retry: false, // a player with too little history 404s; that's an answer, not a fault
  });
}

/**
 * Ranked suggestions across every upcoming matchup.
 *
 * Deliberately NOT cached as long as the schedule: it depends on projections,
 * which move as new games land. Ten minutes is long enough that paging between
 * screens doesn't refetch and short enough that a fresh seed shows up.
 */
export function useTopPicks(league, { days = 8, limit = 25, gameId = null } = {}) {
  // Top Picks are player props; a game-lines-only league (CFB) has none.
  // gameId narrows to one game (the server applies the same rules, without
  // the slate-wide limit cutting that game's picks short).
  const { hasPlayers } = useLeagueMeta(league);
  const game = gameId != null ? `&game_id=${gameId}` : "";
  return useQuery({
    enabled: Boolean(league && hasPlayers),
    queryKey: ["top-picks", league, days, limit, gameId],
    queryFn: () => api.get(`/top-picks?league=${league}&days=${days}&limit=${limit}${game}`),
    staleTime: 10 * 60 * 1000,
  });
}

/**
 * The slate board, every league: upsets, coin flips, totals, and where the
 * model disagrees - read off the posted lines (backend gamelines/board.py,
 * served at /board for CFB, NFL and NBA alike).
 */
export function useBoard(league, { days = 8 } = {}) {
  return useQuery({
    enabled: Boolean(league),
    queryKey: ["board", league, days],
    queryFn: () => api.get(`/board?league=${league}&days=${days}`),
    staleTime: 10 * 60 * 1000,
  });
}
