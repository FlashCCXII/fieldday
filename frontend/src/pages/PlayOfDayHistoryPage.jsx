// src/pages/PlayOfDayHistoryPage.jsx - every Play of the Day, hits and misses (23f).
// Dropping the losers would be cherry-picking: they're all here, as a marked-up
// results sheet (DESIGN.md, "Results"): the record with its sample size first,
// then each day's play with a check or cross and its word.
import React from "react";
import { Check, Minus, X } from "lucide-react";

import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import { usePlayOfDayHistory } from "../hooks/useHub.js";
import { DIRECTION_CLASSES, marketLabel } from "../design/icons.js";
import { formatDay } from "../utils/games.js";
import { lineText, marketWord } from "../utils/sheet.js";
import { cn } from "../utils/cn.js";
import { COPY } from "../copy/index.js";

const H = COPY.potdHistory;
const RESULT = {
  hit: [H.hit, "text-positive", Check],
  miss: [H.missed, "text-negative", X],
  push: [H.tie, "text-content", Minus],
  dnp: [H.dnp, "text-subtle", Minus],
};

export default function PlayOfDayHistoryPage() {
  const q = usePlayOfDayHistory();
  const plays = q.data?.plays ?? [];
  const rec = q.data?.record;
  return (
    <div className="max-w-3xl space-y-6">
      <PageHeader title={H.title} subtitle={H.subtitle} className="!mb-0" />
      {rec?.n ? (
        <div className="flex flex-wrap items-baseline gap-x-4 border-y-[1.5px] border-line-strong py-4">
          <p className="type-stat">{COPY.pastWeeks.record(rec.hits, rec.n)}</p>
          <p className="text-[0.9375rem] text-muted">{H.hitShare(Math.round((100 * rec.hits) / rec.n))}</p>
        </div>
      ) : null}
      {q.isLoading ? <div className="skeleton h-48" /> : plays.length ? (
        <ul className="divide-y divide-line border-b border-line">
          {plays.map((p) => {
            const [label, tone, Icon] = RESULT[p.outcome] ?? [H.pending, "text-subtle", null];
            return (
              <li key={p.day} className="flex min-h-12 items-start gap-3 py-2.5 pr-1">
                <span className="type-agate w-24 shrink-0 pt-0.5">{formatDay(p.day, true)}</span>
                <span className="min-w-0 flex-1">
                  <span className="type-row block truncate">{p.player_name}</span>
                  <span className="type-table block">
                    <span className={cn("font-semibold", DIRECTION_CLASSES[p.side]?.text)}>{lineText(p.side, p.line)}</span>{" "}
                    <span className="text-content">{marketWord(marketLabel(p.market))}</span>
                    <span className="type-agate ml-2">{p.chance}%</span>
                  </span>
                </span>
                <span className={cn("inline-flex shrink-0 items-center gap-1 pt-0.5 text-sm font-semibold", tone)}>
                  {Icon ? <Icon className="h-4 w-4" strokeWidth={2.5} aria-hidden="true" /> : null}
                  {label}
                  {p.actual != null ? <span className="font-mono font-normal text-muted">{p.actual}</span> : null}
                </span>
              </li>
            );
          })}
        </ul>
      ) : <EmptyState title={H.none} description={H.noneHint} />}
    </div>
  );
}
