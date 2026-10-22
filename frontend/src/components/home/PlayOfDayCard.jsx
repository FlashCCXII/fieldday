// src/components/home/PlayOfDayCard.jsx - Play of the Day (23f).
//
// One featured projection a day, picked by rule (backend hub/play_of_day.py),
// frozen once shown, with its whole record one tap away. Worded as a featured
// projection - never "lock", "guaranteed" or advice.
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Plus, Sparkles } from "lucide-react";

import Card from "../ui/Card.jsx";
import Button from "../ui/Button.jsx";
import { usePlayOfDay } from "../../hooks/useHub.js";
import { useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { marketLabel } from "../../design/icons.js";

export default function PlayOfDayCard() {
  const q = usePlayOfDay();
  const slip = useBetSlip();
  const [added, setAdded] = useState(false);
  const p = q.data?.play;
  const rec = q.data?.record;
  if (q.isLoading || !p) return null;
  const side = p.side === "OVER" ? "Over" : "Under";
  const add = () => {
    slip.add({
      league: p.league, gameId: p.game_id, gameDate: p.game_date, matchupLabel: p.matchup, kind: "player",
      subjectId: p.player_id, subjectName: p.player_name, teamAbbr: p.team_abbr, isHome: p.is_home,
      opponentTeamId: p.opponent_team_id, prop: p.market, projected: p.projected,
      line: String(p.line), postedLine: p.line, direction: p.side,
    });
    setAdded(true);
  };
  return (
    <section className="min-w-0">
      <Card className="border-accent/40 bg-accent/5 p-4">
        <p className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-accent-text">
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" /> Play of the Day
        </p>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <p className="type-title text-content">
              <Link to={`/players/${p.league}/${encodeURIComponent(p.player_id)}`} className="hover:underline">{p.player_name}</Link>
              <span className="ml-2 text-sm font-normal text-muted">{p.matchup}</span>
            </p>
            <p className="tnum mt-0.5 text-lg font-semibold text-content">
              {side} {p.line} {marketLabel(p.market).toLowerCase()} <span className="text-accent-text">· {p.chance}% chance</span>
            </p>
            <p className="mt-1 text-sm text-muted">{p.reason}</p>
          </div>
          {p.outcome ? (
            <span className="text-sm font-semibold text-content">
              {p.outcome === "hit" ? "Hit" : p.outcome === "miss" ? "Missed" : p.outcome === "dnp" ? "Didn't play" : "Tie with the line"}
              {p.actual != null ? ` (${p.actual})` : ""}
            </span>
          ) : (
            <Button size="sm" onClick={add} disabled={added}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" /> {added ? "Added" : "Add to slip"}
            </Button>
          )}
        </div>
        <p className="mt-3 text-2xs text-subtle">
          A featured projection, not advice.{" "}
          {rec?.n ? (
            <Link to="/play-of-the-day" className="font-semibold hover:underline">
              Past plays: {rec.hits} of {rec.n} hit
            </Link>
          ) : null}
        </p>
      </Card>
    </section>
  );
}
