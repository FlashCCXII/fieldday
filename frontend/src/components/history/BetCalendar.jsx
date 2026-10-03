// src/components/history/BetCalendar.jsx
//
// Bet history as a month calendar. Each day shows its slips' net result
// (green all won, red all lost, split colour for a mixed day) and a W-L
// count; tapping a day lists that day's slips below. Which day a slip lands
// on is utils/betCalendar.js - by game day (default) or by the day placed.

import React, { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import Card from "../ui/Card.jsx";
import { byDay, localKey, monthGrid } from "../../utils/betCalendar.js";
import { cn } from "../../utils/cn.js";

const TONE = {
  positive: "bg-positive/15 text-positive border-positive/30",
  negative: "bg-negative/15 text-negative border-negative/30",
  mixed: "bg-warning/15 text-content border-warning/30",
  pending: "bg-elevated text-muted border-line-strong border-dashed",
  neutral: "bg-elevated text-muted border-line",
};
const WEEKDAYS = ["S", "M", "T", "W", "T", "F", "S"];

function score(d) {
  const parts = [`${d.won}-${d.lost}`];
  return d.won || d.lost ? parts[0] : d.pending ? `${d.pending} open` : "push";
}

export default function BetCalendar({ slips, renderSlip }) {
  const [basis, setBasis] = useState("game");
  const { days, open } = useMemo(() => byDay(slips, basis), [slips, basis]);
  // Start on the month of the most recent activity, not an empty "today".
  const latest = useMemo(() => Object.keys(days).sort().at(-1), [days]);
  const [month, setMonth] = useState(() => {
    const d = latest ? new Date(`${latest}T12:00:00`) : new Date();
    return new Date(d.getFullYear(), d.getMonth(), 1);
  });
  const [selected, setSelected] = useState(latest ?? null);
  const today = localKey(new Date());
  const grid = monthGrid(month);

  const monthDays = Object.entries(days).filter(([k]) => k.startsWith(localKey(month).slice(0, 7)));
  const mw = monthDays.reduce((n, [, d]) => n + d.won, 0);
  const ml = monthDays.reduce((n, [, d]) => n + d.lost, 0);

  const shift = (n) => setMonth((m) => new Date(m.getFullYear(), m.getMonth() + n, 1));
  const picked = selected ? days[selected] : null;

  return (
    <div className="space-y-3">
      <Card className="p-3 sm:p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            <button type="button" onClick={() => shift(-1)} aria-label="Previous month"
                    className="rounded-md p-1.5 text-muted hover:bg-elevated hover:text-content">
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <p className="type-title min-w-[8.5rem] text-center">
              {month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}
            </p>
            <button type="button" onClick={() => shift(1)} aria-label="Next month"
                    className="rounded-md p-1.5 text-muted hover:bg-elevated hover:text-content">
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <div className="flex items-center gap-3">
            {mw + ml ? <span className="tnum text-sm text-muted">{mw}-{ml} this month</span> : null}
            <div role="radiogroup" aria-label="Show bets by" className="flex gap-0.5 rounded-lg border border-line bg-canvas p-0.5">
              {[["game", "Game day"], ["placed", "Placed"]].map(([id, label]) => (
                <button key={id} type="button" role="radio" aria-checked={basis === id} onClick={() => setBasis(id)}
                        className={cn("rounded-md px-2.5 py-1 text-xs font-semibold",
                          basis === id ? "bg-elevated text-content" : "text-subtle hover:text-content")}>
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-7 gap-1 text-center">
          {WEEKDAYS.map((w, i) => <span key={i} className="pb-1 text-2xs font-semibold text-subtle">{w}</span>)}
          {grid.map((d) => {
            const key = localKey(d);
            const info = days[key];
            const inMonth = d.getMonth() === month.getMonth();
            return (
              <button
                key={key}
                type="button"
                disabled={!info}
                onClick={() => setSelected(key)}
                aria-pressed={selected === key}
                aria-label={`${d.toDateString()}${info ? `: ${score(info)}` : ""}`}
                className={cn(
                  "flex aspect-square min-h-[2.75rem] flex-col items-center justify-center rounded-lg border text-xs transition-colors sm:aspect-[4/3]",
                  info ? TONE[info.tone] : "border-transparent text-subtle",
                  !inMonth && "opacity-40",
                  selected === key && "ring-2 ring-accent ring-offset-1 ring-offset-surface",
                  key === today && !info && "border-line"
                )}
              >
                <span className={cn("tnum", key === today && "font-bold text-content")}>{d.getDate()}</span>
                {info ? <span className="tnum hidden text-2xs font-semibold sm:block">{score(info)}</span> : null}
              </button>
            );
          })}
        </div>
      </Card>

      {picked ? (
        <Card className="overflow-hidden">
          <p className="border-b border-line px-4 py-2.5 type-title sm:px-5">
            {new Date(`${selected}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" })}
            <span className="tnum ml-2 text-sm font-normal text-muted">{score(picked)}</span>
          </p>
          <ul>{picked.slips.map(renderSlip)}</ul>
        </Card>
      ) : null}

      {basis === "game" && open.length ? (
        <Card className="overflow-hidden">
          <p className="border-b border-line px-4 py-2.5 type-title sm:px-5">
            Open <span className="ml-1 text-sm font-normal text-muted">{open.length}</span>
          </p>
          <ul>{open.map(renderSlip)}</ul>
        </Card>
      ) : null}
    </div>
  );
}
