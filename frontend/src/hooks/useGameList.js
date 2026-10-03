// src/hooks/useGameList.js
//
// This week's games in schedule order, and where `gameId` sits in them.
import { useSchedule } from "./useSchedule.js";

export function useGameList(league, gameId) {
  const { data } = useSchedule(league);
  const games = data ?? [];
  const idx = games.findIndex((g) => String(g.game_id) === String(gameId));
  return {
    games,
    idx,
    prev: idx > 0 ? games[idx - 1] : null,
    next: idx >= 0 && idx < games.length - 1 ? games[idx + 1] : null,
  };
}

