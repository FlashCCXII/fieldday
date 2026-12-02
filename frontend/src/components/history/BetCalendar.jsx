// src/components/history/BetCalendar.jsx
//
// My Picks as a month calendar (item 12). Each day shows its slips' net result
// (green all won, red all lost, split colour for a mixed day) and a W-L
// count; tapping a day lists that day's slips below. Which day a slip lands
// on is utils/betCalendar.js - by game day (default) or by the day placed.

import React, { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import SectionHead from "../sheet/SectionHead.jsx";
import { Segmented } from "../filters/FilterBar.jsx";
import { byDay, localKey, monthGrid } from "../../utils/betCalendar.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";

const NAV = "inline-flex h-11 w-11 items-center justify-center rounded border border-content text-content hover:bg-elevated";
// A day's result as a pen outline, not a tinted fill (DESIGN.md: color is pen work).
const TONE = {
  positive: "border-positive text-positive font-semibold",
  negative: "border-negative text-negative font-semibold",
  mixed: "border-warning text-content",
  pending: "border-dashed border-line-strong text-muted",
  neutral: "border-line text-muted",
};
const WEEKDAYS = ["S", "M", "T", "W", "T", "F", "S"];

function score(d) {
  const parts = [`${d.won}-${d.lost}`];
  return d.won || d.lost ? parts[0] : d.pending ? `${d.pending} pending` : "tie";
}

export default function BetCalendar({ slips, renderSlip }) {
  const [basis, setBasis] = useState("game");
  const { days, open } = useMemo(() => byDay(slips, basis), [slips, basis]);
  // Opens on this month with today highlighted (23d); today's picks, if
  // any, are shown below straight away.
  const today = localKey(new Date());
  const [month, setMonth] = useState(() => new Date(new Date().getFullYear(), new Date().getMonth(), 1));
  const [selected, setSelected] = useState(today);
  const grid = monthGrid(month);

  const monthDays = Object.entries(days).filter(([k]) => k.startsWith(localKey(month).slice(0, 7)));
  const mw = monthDays.reduce((n, [, d]) => n + d.won, 0);
  const ml = monthDays.reduce((n, [, d]) => n + d.lost, 0);

  const shift = (n) => setMonth((m) => new Date(m.getFullYear(), m.getMonth() + n, 1));
  const picked = selected ? days[selected] : null;

  return (
    <div className="space-y-3">
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            <button type="button" onClick={() => shift(-1)} aria-label="Previous month" className={NAV}>
              <ChevronLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            </button>
            <p className="type-row min-w-[8.5rem] text-center">
              {month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}
            </p>
            <button type="button" onClick={() => shift(1)} aria-label="Next month" className={NAV}>
              <ChevronRight className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            </button>
          </div>
          <div className="flex items-center gap-3">
            {mw + ml ? <span className="type-agate">{mw}-{ml} this month</span> : null}
            <Segmented label={COPY.picks.calendarBy} value={basis} onChange={setBasis}
                       options={[["game", COPY.picks.byResult], ["placed", COPY.picks.byPlaced]]} />
          </div>
        </div>

        <div className="grid grid-cols-7 gap-1 text-center">
          {WEEKDAYS.map((w, i) => <span key={i} className="type-agate pb-1">{w}</span>)}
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
                  "flex aspect-square min-h-[2.75rem] flex-col items-center justify-center rounded-sm border font-mono text-xs transition-colors sm:aspect-[4/3]",
                  info ? TONE[info.tone] : "border-transparent text-subtle",
                  !inMonth && "opacity-40",
                  selected === key && "ring-2 ring-accent ring-offset-1 ring-offset-surface",
                  key === today && !info && "border-content"
                )}
              >
                <span className={cn("tnum", key === today && "font-bold text-content")}>{d.getDate()}</span>
                {info ? <span className="tnum hidden text-xs font-semibold sm:block">{score(info)}</span> : null}
              </button>
            );
          })}
        </div>
      </div>

      {picked ? (
        <section>
          <SectionHead title={new Date(`${selected}T12:00:00`).toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" })}
                       note={score(picked)} />
          <ul className="border-b border-line">{picked.slips.map(renderSlip)}</ul>
        </section>
      ) : null}

      {basis === "game" && open.length ? (
        <section>
          <SectionHead title={COPY.picks.pendingHead} note={String(open.length)} />
          <ul className="border-b border-line">{open.map(renderSlip)}</ul>
        </section>
      ) : null}
    </div>
  );
}
