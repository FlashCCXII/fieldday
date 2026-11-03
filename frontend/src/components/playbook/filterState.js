// src/components/playbook/filterState.js - shared Playbook filter helpers
// (kept out of the component files so React fast refresh stays happy).
import { useMemo } from "react";
import { marketLabel } from "../../design/icons.js";

export const MORE_KEYS = ["window", "side", "max_per_game", "one_per_team", "posted_only", "min_games"];
export const MORE_DEFAULTS = { window: "week", side: "", max_per_game: 1, one_per_team: false, posted_only: false, min_games: 5 };

/** Games and stats in the pool, per sport, in the registry's sport order. */
export function useSportGroups(pool, sports, leagues) {
  return useMemo(() => {
    const order = leagues.map((l) => l.id);
    const groups = new Map();
    for (const p of pool) {
      if (sports.length && !sports.includes(p.league)) continue;
      if (!groups.has(p.league)) groups.set(p.league, { games: new Map(), stats: new Set() });
      const g = groups.get(p.league);
      g.games.set(`${p.league}:${p.game_id}`, { label: p.matchup, day: p.game_date });
      g.stats.add(p.prop);
    }
    return [...groups.entries()]
      .sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]))
      .map(([id, g]) => ({
        id,
        name: leagues.find((l) => l.id === id)?.short_name ?? id.toUpperCase(),
        games: [...g.games.entries()].sort((a, b) => String(a[1].day).localeCompare(String(b[1].day)) || a[1].label.localeCompare(b[1].label)),
        stats: [...g.stats].sort((a, b) => marketLabel(a).localeCompare(marketLabel(b))).map((m) => `${id}:${m}`),
      }));
  }, [pool, sports, leagues]);
}

