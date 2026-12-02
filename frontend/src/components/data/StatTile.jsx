// src/components/data/StatTile.jsx
//
// One market in the projection view, as a ruled row: the market and our
// projection (DESIGN.md: the unit is the row, not a grid of rounded cards).
// A real button, so keyboards reach it. The chosen one is Ink bold with a
// Rule Blue bar.

import React from "react";
import { cn } from "../../utils/cn.js";
import { formatStatValue } from "../../utils/format.js";

export default function StatTile({ statKey, label, value, selected, onSelect }) {
  return (
    <button
      type="button"
      onClick={() => onSelect(statKey)}
      aria-pressed={selected}
      className={cn(
        "flex min-h-12 w-full items-center justify-between gap-2 border-b border-l-[3px] border-b-line pl-2 pr-1 text-left",
        selected ? "border-l-accent bg-elevated" : "border-l-transparent hover:bg-elevated"
      )}
    >
      <span className={cn("min-w-0 py-1 text-sm leading-tight wdth-90", selected ? "font-bold text-content" : "text-muted")}>{label}</span>
      <span className="shrink-0 font-mono text-sm font-semibold tnum text-content">{formatStatValue(statKey, value)}</span>
    </button>
  );
}
