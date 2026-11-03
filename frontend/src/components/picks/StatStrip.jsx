// src/components/picks/StatStrip.jsx - the one pattern for a pick (item 25b):
//
//     Averaging 4.3 · Expected 3.8 · Line 6.5   [UNDER]  79%
//
// Labelled numbers instead of a generated sentence. Used on Playbook results,
// Play of the Day and Top Picks, so people learn it once. "Averaging" and
// "Line" carry a "?" with the plain definition (copy GLOSSARY).
import React from "react";

import InfoTip from "../ui/InfoTip.jsx";
import { COPY, averagingTerm } from "../../copy/index.js";
import { cn } from "../../utils/cn.js";

const fmt = (v) => (v == null || Number.isNaN(Number(v)) ? "-" : Number(v).toFixed(1).replace(/\.0$/, ""));

export function SidePill({ direction, className }) {
  const over = direction === "OVER";
  return (
    <span className={cn("inline-flex items-center rounded px-1.5 py-0.5 text-2xs font-bold uppercase tracking-wide",
                        over ? "bg-positive/15 text-positive" : "bg-accent/15 text-accent-text", className)}>
      {over ? "Over" : "Under"}
    </span>
  );
}

export default function StatStrip({ pick, showSide = true, showChance = true, tips = true, className }) {
  const items = [
    [COPY.strip.averaging, fmt(pick.recent_avg), tips ? averagingTerm(pick.league) : null],
    [COPY.strip.expected, fmt(pick.projected), tips ? "expected" : null],
    [COPY.strip.line, fmt(pick.line), tips ? "line" : null],
  ];
  return (
    <div className={cn("flex flex-wrap items-center gap-x-2 gap-y-1 text-xs", className)}>
      {items.map(([label, value, term], i) => (
        <span key={label} className="inline-flex items-center text-muted">
          {i ? <span aria-hidden="true" className="mr-2 text-subtle">·</span> : null}
          {label}&nbsp;<span className="tnum font-semibold text-content">{value}</span>
          {term ? <InfoTip term={term} /> : null}
        </span>
      ))}
      {showSide ? <SidePill direction={pick.direction} /> : null}
      {showChance && pick.probability != null ? (
        <span className="tnum font-semibold text-accent-text">{COPY.strip.chance(pick.probability)}</span>
      ) : null}
    </div>
  );
}
