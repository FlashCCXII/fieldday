// src/components/data/SlateBoard.jsx
//
// The slate board, every league (CFB in place of Top Picks; NFL/NBA beside them).
// Deliberately not "picks": the backtests found the line beats our model,
// so this sorts the slate by facts read off the lines - upset chances, close
// games, totals - and shows the model's disagreements with that caveat
// attached (backend/gamelines/board.py).

import React from "react";
import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";

import Button from "../ui/Button.jsx";
import SectionHead from "../sheet/SectionHead.jsx";
import TeamBadge from "./TeamBadge.jsx";
import TeamRecord from "./TeamRecord.jsx";
import { recordOf } from "../../utils/games.js";
import { useBoard } from "../../hooks/useSchedule.js";
import { useLeagueMeta } from "../../hooks/useLeagues.js";
import QuickAdd from "./QuickAdd.jsx";
import { selectionFromRadar } from "../../utils/quickAdd.js";
import { sheetTime } from "../../utils/sheet.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

function Item({ league, sport, item }) {
  const g = item.game;
  const brand = item.side === "home" ? g.home_brand : g.away_brand;
  const abbr = item.side === "home" ? g.home_team_abbr : g.away_team_abbr;
  const other = item.side === "home" ? (g.away_team_abbr ?? g.away_team_name) : (g.home_team_abbr ?? g.home_team_name);
  return (
    <li>
      <Link to={`/matchups/${league}/${g.game_id}?team=${item.side}`}
            className="flex min-h-12 items-center gap-3 py-2.5 pr-1 hover:bg-elevated">
        <TeamBadge brand={brand} abbr={abbr} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="type-row truncate">
            {item.team_name} <TeamRecord record={recordOf(g, item.side)} />{" "}
            <span className="font-normal text-subtle">{item.side === "home" ? "vs" : "@"} {other}</span>
          </p>
          <p className="type-table truncate">{[sheetTime(g), item.detail].filter(Boolean).join(", ")}</p>
        </div>
        <span className="shrink-0 whitespace-nowrap font-mono text-sm font-semibold tnum text-content">{item.headline}</span>
        <QuickAdd selection={selectionFromRadar(league, sport, item)} label={`${item.team_name} ${item.market === "MONEYLINE" ? "to win" : "spread"}`} />
        <ChevronRight className="h-4 w-4 shrink-0 text-subtle" strokeWidth={1.75} aria-hidden="true" />
      </Link>
    </li>
  );
}

export default function SlateBoard({ league, perSection, sections: only, className }) {
  const { data, isLoading, isError, error, refetch } = useBoard(league);
  const meta = useLeagueMeta(league);

  if (isLoading) {
    return (
      <div className={cn("grid gap-8 lg:grid-cols-2", className)} aria-hidden="true">
        {Array.from({ length: 4 }).map((_, i) => <div key={i} className="skeleton h-48" />)}
      </div>
    );
  }
  if (isError) {
    return (
      <div className="space-y-3 border-t-[1.5px] border-line-strong py-4">
        <p className="type-body">{COPY.sheet.loadFailed}</p>
        <Button variant="secondary" size="sm" onClick={() => refetch()}>{COPY.gamesPage.tryAgain}</Button>
        {error?.message ? <p className="type-agate">{error.message}</p> : null}
      </div>
    );
  }
  const sections = (data?.sections ?? []).filter((s) => s.items.length && (!only || only.includes(s.key)));
  if (!sections.length) {
    return <p className="type-body border-t-[1.5px] border-line-strong py-4">{COPY.radar.none}</p>;
  }

  return (
    <div className={cn("grid gap-x-10 gap-y-8 lg:grid-cols-2", className)}>
      {sections.map((s) => (
        <section key={s.key} aria-label={s.title} className={cn("min-w-0", s.key === "model_gaps" && "lg:col-span-2")}>
          <SectionHead title={s.title} />
          <p className="type-agate pb-1 pt-2">{s.blurb}</p>
          <ul className="divide-y divide-line border-b border-line">
            {s.items.slice(0, perSection ?? s.items.length).map((it) => (
              <Item key={`${s.key}-${it.game.game_id}-${it.side}`} league={league} sport={meta.sport} item={it} />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
