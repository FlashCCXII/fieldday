// src/hooks/useExtraStats.js
//
// "+ Add stat": markets beyond a player's position defaults that he has
// actually recorded (backend /nfl/players/{id}/markets), and which of them
// the user has added - remembered per player in this browser.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { useLeagueMeta } from "./useLeagues.js";

const key = (pid) => `fieldday.extraStats.${pid}`;

function read(pid) {
  try {
    return JSON.parse(window.localStorage.getItem(key(pid)) || "[]");
  } catch {
    return [];
  }
}

export function useExtraStats(league, playerId, enabled) {
  // NFL: markets he's recorded. NHL / MLB / WNBA: every market offered for
  // his position (backend gamelines/routes.player_markets) - same shape.
  const { isGameLines } = useLeagueMeta(league);
  const on = Boolean(enabled && (league === "nfl" || isGameLines) && playerId != null);
  const { data } = useQuery({
    enabled: on,
    queryKey: ["player-markets", league, playerId],
    queryFn: () => api.get(league === "nfl"
      ? `/nfl/players/${encodeURIComponent(playerId)}/markets`
      : `/leagues/${league}/players/${encodeURIComponent(playerId)}/markets`),
    staleTime: 30 * 60 * 1000,
  });
  // Keyed by player: the panel stays mounted while the player changes.
  const [store, setStore] = useState({});
  const added = playerId == null ? [] : store[playerId] ?? read(playerId);
  const add = (market) => {
    const next = [...new Set([...added, market])];
    setStore((s) => ({ ...s, [playerId]: next }));
    try { window.localStorage.setItem(key(playerId), JSON.stringify(next)); } catch { /* not remembered */ }
  };
  const available = (data ?? []).filter((m) => !m.default).map((m) => m.market);
  return { available, added: added.filter((m) => available.includes(m)), add };
}
