// src/components/sheet/TeamProps.jsx - a game's team props, out on the page
// (DESIGN.md, "Game row": team props are a visible section, not a button).
//
// One request (the home side's team summary, the same query the projection
// panel makes, so it's shared) gives our points, margin, total and winner.
// The away side's points are the total less the home side's. Each row sits
// next to the posted line where there is one, and opens the full team view
// (chances, every team market, Add to slip).
import React from "react";

import TeamBadge from "../data/TeamBadge.jsx";
import { useProjectionSummary } from "../../hooks/useProjections.js";
import { formatSpread } from "../../utils/games.js";
import { oursText } from "../../utils/sheet.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";
import SectionHead from "./SectionHead.jsx";

const G = COPY.game;
const COLS = "grid shrink-0 grid-cols-[6rem_4.5rem] gap-x-3 text-right sm:grid-cols-[7.5rem_5.5rem]";

function Row({ label, badge, projected, line, onOpen }) {
  return (
    <li>
      <button type="button" onClick={onOpen}
              className="flex min-h-12 w-full items-center justify-between gap-3 py-2.5 pr-1 text-left hover:bg-elevated">
        <span className="flex min-w-0 items-center gap-2">
          {badge}
          <span className="type-row truncate">{label}</span>
        </span>
        <span className={cn(COLS, "font-mono text-sm tnum")}>
          <span className="font-semibold text-content">{projected}</span>
          <span className="text-muted">{line ?? ""}</span>
        </span>
      </button>
    </li>
  );
}

export default function TeamProps({ league, gameId, matchup, onOpenTeam }) {
  const m = matchup;
  const home = useProjectionSummary({
    league, mode: "team", subject: { id: m.home_team_id }, opponent: { id: m.away_team_id },
    isHome: true, enabled: true, gameId,
  });
  const d = home.data;
  const abbr = (side) => (side === "home" ? m.home_team_abbr ?? m.home_team_name : m.away_team_abbr ?? m.away_team_name);
  const badge = (side) => (
    <TeamBadge brand={side === "home" ? m.home_brand : m.away_brand} abbr={abbr(side)} size="sm" />
  );

  let rows = null;
  if (d && d.TEAM_POINTS != null && d.COMBINED_SCORE != null) {
    const homePts = Number(d.TEAM_POINTS);
    const total = Number(d.COMBINED_SCORE);
    const margin = d.SPREAD != null ? Number(d.SPREAD) : homePts - (total - homePts);
    const leader = margin > 0 ? "home" : margin < 0 ? "away" : null;
    const winner = d.MONEYLINE === m.home_team_name ? "home" : d.MONEYLINE === m.away_team_name ? "away" : leader;
    rows = [
      { key: "away", label: G.points(abbr("away")), badge: badge("away"), projected: oursText(total - homePts), side: "away" },
      { key: "home", label: G.points(abbr("home")), badge: badge("home"), projected: oursText(homePts), side: "home" },
      { key: "win", label: G.winner, projected: winner ? abbr(winner) : G.even, side: winner ?? "home" },
      { key: "margin", label: G.margin, projected: leader ? G.by(abbr(leader), oursText(Math.abs(margin))) : G.even,
        line: formatSpread(m), side: leader ?? "home" },
      { key: "total", label: G.total, projected: oursText(total), line: m.total_line != null ? String(Number(m.total_line)) : null, side: "home" },
    ];
  }

  return (
    <section aria-labelledby="team-props" className="min-w-0">
      <SectionHead id="team-props" title={G.teamProps} note={G.teamNote} />
      {home.isLoading ? (
        <ul className="divide-y divide-line" aria-hidden="true">
          {Array.from({ length: 5 }).map((_, i) => <li key={i} className="py-3"><div className="skeleton h-6" /></li>)}
        </ul>
      ) : !rows ? (
        <p className="type-body py-3 text-sm">{G.teamFailed}</p>
      ) : (
        <>
          <div className="flex justify-end py-1.5 pr-1" aria-hidden="true">
            <span className={cn(COLS, "type-agate")}><span>{G.cols.projected}</span><span>{G.cols.line}</span></span>
          </div>
          <ul className="divide-y divide-line border-b border-line">
            {rows.map((r) => <Row key={r.key} {...r} onOpen={() => onOpenTeam(r.side === "home")} />)}
          </ul>
          <p className="type-agate pt-2">{G.teamHint}</p>
        </>
      )}
    </section>
  );
}
