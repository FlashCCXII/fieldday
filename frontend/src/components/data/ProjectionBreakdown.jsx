// src/components/data/ProjectionBreakdown.jsx
//
// "How we got here": the projection as the steps that built it.
//
//   Last 10 games             62.4
//   Recent games weighted up  +1.3
//   History vs HOU            +1.4   4 past meetings
//   Home games                +8.2
//   HOU defence       ×0.92   −5.9
//   Projection                67.4
//
// The steps come from the engine as it computed them (backend
// core/breakdown.py), so they add up to the projection exactly - unlike the
// old rows (recent avg / vs opponent avg / home-away avg), which were raw
// averages that never reconciled with the headline.
//
// Deltas are drawn in ink, not over/under or won/lost colours: a step that
// lowers the projection isn't "under" and isn't "bad". docs/DESIGN-SYSTEM.md.

import React from "react";
import { formatStatValue } from "../../utils/format.js";
import { cn } from "../../utils/cn.js";

function signed(n) {
  const r = Math.round(n * 10) / 10;
  if (r === 0) return n > 0 ? "+0.0" : "−0.0";
  return `${r > 0 ? "+" : "−"}${Math.abs(r).toFixed(1)}`;
}

export default function ProjectionBreakdown({ market, steps, className }) {
  if (!steps?.length) return null;
  const start = steps[0];
  const final = steps[steps.length - 1];
  const middle = steps.slice(1, -1);
  const biggest = Math.max(0.1, ...middle.map((s) => Math.abs(s.delta || 0)));
  // Spread steps are the team's expected MARGIN (+ = wins by), not a book
  // line - formatStatValue would flip them to book style, so show them signed.
  const spread = String(market || "").toUpperCase() === "SPREAD";
  const fmt = (v) => (spread ? signed(v) : formatStatValue(market, v));

  return (
    <div className={className}>
      <p className="type-overline mb-2">How we got here</p>
      <ol className="divide-y divide-line rounded-lg border border-line">
        <li className="flex items-baseline justify-between gap-3 px-3 py-2">
          <span className="text-sm text-muted">{start.label}</span>
          <span className="type-stat-md text-content">{fmt(start.value)}</span>
        </li>
        {middle.map((s) => {
          const share = Math.abs(s.delta || 0) / biggest;
          const up = (s.delta || 0) >= 0;
          return (
            <li key={s.key} className="px-3 py-2">
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 text-sm text-content">
                  {s.label}
                  {s.kind === "mult" ? (
                    <span className="tnum ml-1.5 rounded bg-elevated px-1 py-0.5 text-2xs text-muted">
                      ×{s.factor.toFixed(2)}
                    </span>
                  ) : null}
                </span>
                <span className="tnum shrink-0 text-sm font-semibold text-content">{signed(s.delta)}</span>
              </div>
              <div className="mt-1 flex items-center gap-2">
                {/* Magnitude bar, relative to the biggest step - shows which
                    inputs actually moved the number. Ink, not direction colour. */}
                <div className="relative h-1 flex-1 rounded-full bg-elevated" aria-hidden="true">
                  <div
                    className={cn("absolute top-0 h-1 rounded-full", up ? "left-1/2 bg-content/50" : "right-1/2 bg-content/30")}
                    style={{ width: `${Math.max(2, share * 50)}%` }}
                  />
                </div>
                {s.note ? <span className="max-w-[55%] truncate text-2xs text-subtle">{s.note}</span> : null}
              </div>
            </li>
          );
        })}
        <li className="flex items-baseline justify-between gap-3 bg-surface px-3 py-2">
          <span className="text-sm font-semibold text-content">{final.label}</span>
          <span className="type-stat-md text-content">{fmt(final.value)}</span>
        </li>
      </ol>
      {spread ? <p className="mt-1.5 text-2xs text-subtle">Expected winning margin: +7 means wins by 7 (a book writes that as −7).</p> : null}
    </div>
  );
}
