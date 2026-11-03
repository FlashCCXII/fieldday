// src/components/matchup/GamePicks.jsx
//
// Top Picks for ONE game, on that game's page. Same rules as the Picks tab
// (backend get_top_picks with game_id), so a pick here is a pick there.
// Renders nothing for leagues without player props or a game with no picks.

import React from "react";
import { Link } from "react-router-dom";
import PickCard from "../data/PickCard.jsx";
import { useTopPicks } from "../../hooks/useSchedule.js";

// 26e: six cards here; the rest are one tap away on the Picks tab.
const SHOW = 6;

export default function GamePicks({ league, gameId }) {
  const { data, isLoading } = useTopPicks(league, { gameId: Number(gameId), limit: 12, days: 21 });
  if (isLoading) {
    return <div className="skeleton h-40 rounded-card" />;
  }
  const picks = data ?? [];
  if (!picks.length) return null;
  return (
    <section>
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <h2 className="type-section">Top picks in this game</h2>
        <Link to={`/picks?sport=${league}&game=${gameId}`} className="text-xs font-semibold text-accent-text hover:underline">
          {picks.length > SHOW ? `See all (${picks.length})` : "On the Picks tab"}
        </Link>
      </div>
      <div className="-mx-4 flex snap-x snap-mandatory gap-3 overflow-x-auto px-4 pb-1 sm:mx-0 sm:grid sm:grid-cols-2 sm:overflow-visible sm:px-0 xl:grid-cols-3">
        {picks.slice(0, SHOW).map((p) => (
          <PickCard key={`${p.player_id}-${p.prop}`} pick={p} className="w-[15.5rem] shrink-0 snap-start sm:w-auto" />
        ))}
      </div>
    </section>
  );
}
