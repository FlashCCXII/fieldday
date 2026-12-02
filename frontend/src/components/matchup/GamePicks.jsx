// src/components/matchup/GamePicks.jsx
//
// Top plays for ONE game, on that game's page, first (DESIGN.md, "Pages").
// Same rules as the Top plays page (backend get_top_picks with game_id), so a
// play here is a play there, and it's marked the same way. Renders nothing
// for a game with no picks.

import React from "react";
import PlayRow, { PlayHeads } from "../sheet/PlayRow.jsx";
import SectionHead from "../sheet/SectionHead.jsx";
import { useTopPicks } from "../../hooks/useSchedule.js";
import { useNow } from "../../hooks/useNow.js";
import { COPY } from "../../copy/index.js";

// Six here; the rest are one tap away on Top plays.
const SHOW = 6;

export default function GamePicks({ league, gameId }) {
  const now = useNow();
  const { data, isLoading } = useTopPicks(league, { gameId: Number(gameId), limit: 12, days: 21 });
  if (isLoading) return <div className="skeleton h-40" />;
  const picks = data ?? [];
  if (!picks.length) return null;
  return (
    <section aria-labelledby="game-plays" className="min-w-0">
      <SectionHead id="game-plays" title={COPY.game.topPlays}
                   to={picks.length > SHOW ? `/picks?sport=${league}&game=${gameId}` : null}
                   linkLabel={COPY.game.seeAll(picks.length)} />
      <PlayHeads />
      <ol className="divide-y divide-line border-b border-line">
        {picks.slice(0, SHOW).map((p, i) => (
          <PlayRow key={`${p.player_id}-${p.prop}`} pick={p} rank={i + 1} marked index={i} now={now} />
        ))}
      </ol>
    </section>
  );
}
