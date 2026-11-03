// src/components/home/PlayOfDayCard.jsx - Play of the Day (23f).
//
// One featured projection a day, picked by rule (backend hub/play_of_day.py),
// frozen once shown. Worded as a featured projection - never "lock",
// "guaranteed" or advice. Item 25e: the card face carries only the pick and
// its stat strip; how it's chosen, the past record (the proof it isn't
// cherry-picked) and the not-advice line live behind the "i" button.
import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Info, Plus, Sparkles } from "lucide-react";

import Card from "../ui/Card.jsx";
import Button from "../ui/Button.jsx";
import Modal from "../ui/Modal.jsx";
import StatStrip from "../picks/StatStrip.jsx";
import AvailabilityTag from "../data/AvailabilityTag.jsx";
import { COPY } from "../../copy/index.js";
import { usePlayOfDay } from "../../hooks/useHub.js";
import { useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { marketLabel } from "../../design/icons.js";

export default function PlayOfDayCard() {
  const q = usePlayOfDay();
  const slip = useBetSlip();
  const [added, setAdded] = useState(false);
  const [info, setInfo] = useState(false);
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
        <div className="flex items-center justify-between gap-2">
          <p className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-accent-text">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" /> Play of the Day
          </p>
          <button type="button" onClick={() => setInfo(true)} aria-label="How this pick is chosen"
                  className="rounded-full p-1 text-subtle hover:bg-elevated hover:text-content">
            <Info className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <p className="type-title text-content">
              <Link to={`/players/${p.league}/${encodeURIComponent(p.player_id)}`} className="hover:underline">{p.player_name}</Link>
              <span className="ml-2 text-sm font-normal text-muted">{p.matchup}</span>
            </p>
            <p className="tnum mt-0.5 text-lg font-semibold text-content">
              {side} {p.line} {marketLabel(p.market).toLowerCase()} <span className="text-accent-text">· {p.chance}% chance</span>
            </p>
            {p.status ? (
              <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                <AvailabilityTag status={p.status} />
                {p.availability === "out" ? COPY.availability.potdOut : p.availability === "uncertain" ? COPY.availability.potdWaiting : null}
              </p>
            ) : null}
            <StatStrip className="mt-1.5"
                       pick={{ league: p.league, recent_avg: p.recent_avg, projected: p.projected, line: p.line, direction: p.side }}
                       showChance={false} />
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
        <Modal open={info} onClose={() => setInfo(false)} title="How this pick is chosen">
          <ul className="list-disc space-y-1.5 pl-5 text-sm text-content">
            <li>One pick a day, chosen by a fixed rule.</li>
            <li>An app must have posted the line.</li>
            <li>It has the highest chance for today or tomorrow.</li>
            <li>The same player can't be picked twice in a week.</li>
            <li>Once shown, it doesn't change.</li>
          </ul>
          <p className="mt-4 text-sm text-content">
            {rec?.n ? <>Past plays: <span className="font-semibold">{rec.hits} of {rec.n} hit</span>. </> : "No past plays yet. "}
            <Link to="/play-of-the-day" className="font-semibold text-accent-text hover:underline" onClick={() => setInfo(false)}>See every one</Link>
          </p>
          {rec?.n && rec.n < 30 ? <p className="mt-1 text-xs text-subtle">That's a small sample. Give it time.</p> : null}
          <p className="mt-4 text-xs text-subtle">A featured pick, not advice.</p>
        </Modal>
      </Card>
    </section>
  );
}
