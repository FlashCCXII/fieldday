// src/components/data/SlateBoard.jsx
//
// The slate board, every league (CFB in place of Top Picks; NFL/NBA beside them).
// Deliberately not "picks": the backtests found the line beats our model,
// so this sorts the slate by facts read off the lines - upset chances, close
// games, totals - and shows the model's disagreements with that caveat
// attached (backend/gamelines/board.py).

import React from "react";
import { Link } from "react-router-dom";
import { AlertCircle, ChevronRight, Flame, Scale, Shield, Swords, Zap } from "lucide-react";

import Card from "../ui/Card.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import TeamBadge from "./TeamBadge.jsx";
import TeamRecord from "./TeamRecord.jsx";
import { recordOf } from "../../utils/games.js";
import { useBoard } from "../../hooks/useSchedule.js";
import { useLeagueMeta } from "../../hooks/useLeagues.js";
import QuickAdd from "./QuickAdd.jsx";
import { selectionFromRadar } from "../../utils/quickAdd.js";
import { formatStart } from "../../utils/games.js";
import { cn } from "../../utils/cn.js";

const ICONS = { upsets: Zap, coin_flips: Scale, shootouts: Flame, grinders: Shield, model_gaps: Swords };

function Item({ league, sport, item }) {
  const g = item.game;
  const brand = item.side === "home" ? g.home_brand : g.away_brand;
  const abbr = item.side === "home" ? g.home_team_abbr : g.away_team_abbr;
  const other = item.side === "home" ? (g.away_team_abbr ?? g.away_team_name) : (g.home_team_abbr ?? g.home_team_name);
  return (
    <li>
      <Link to={`/matchups/${league}/${g.game_id}?team=${item.side}`}
            className="group flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-elevated">
        <TeamBadge brand={brand} abbr={abbr} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-content group-hover:text-accent-text">
            {item.team_name} <TeamRecord record={recordOf(g, item.side)} />{" "}
            <span className="font-normal text-subtle">{item.side === "home" ? "vs" : "@"} {other}</span>
          </p>
          <p className="truncate text-2xs text-subtle">{formatStart(g)} · {item.detail}</p>
        </div>
        <span className="tnum shrink-0 whitespace-nowrap text-sm font-semibold text-content">{item.headline}</span>
        <QuickAdd selection={selectionFromRadar(league, sport, item)} label={`${item.team_name} ${item.market === "MONEYLINE" ? "to win" : "spread"}`} />
        <ChevronRight className="h-4 w-4 shrink-0 text-subtle" aria-hidden="true" />
      </Link>
    </li>
  );
}

export default function SlateBoard({ league, perSection, sections: only, className }) {
  const { data, isLoading, isError, error, refetch } = useBoard(league);
  const meta = useLeagueMeta(league);

  if (isLoading) {
    return (
      <div className={cn("grid gap-4 lg:grid-cols-2", className)}>
        {Array.from({ length: 4 }).map((_, i) => <div key={i} className="skeleton h-48 rounded-card" />)}
      </div>
    );
  }
  if (isError) {
    return (
      <Card>
        <EmptyState icon={AlertCircle} tone="negative" title="Couldn't load Game Radar" description={error?.message}
                    action={<Button variant="secondary" size="sm" onClick={() => refetch()}>Retry</Button>} />
      </Card>
    );
  }
  const sections = (data?.sections ?? []).filter((s) => s.items.length && (!only || only.includes(s.key)));
  if (!sections.length) {
    return (
      <Card>
        <EmptyState title="No lines posted yet"
                    description="Check back once spreads and totals are out." />
      </Card>
    );
  }

  return (
    <div className={cn("grid gap-4 lg:grid-cols-2", className)}>
      {sections.map((s) => {
        const Icon = ICONS[s.key] ?? Scale;
        return (
          <Card key={s.key} className={cn("overflow-hidden", s.key === "model_gaps" && "lg:col-span-2")}>
            <div className="px-4 pb-2 pt-4">
              <p className="flex items-center gap-1.5 type-title">
                <Icon className="h-4 w-4 text-subtle" aria-hidden="true" />
                {s.title}
              </p>
              <p className="type-meta mt-0.5">{s.blurb}</p>
            </div>
            <ul className="divide-y divide-line border-t border-line">
              {s.items.slice(0, perSection ?? s.items.length).map((it) => (
                <Item key={`${s.key}-${it.game.game_id}-${it.side}`} league={league} sport={meta.sport} item={it} />
              ))}
            </ul>
          </Card>
        );
      })}
    </div>
  );
}
