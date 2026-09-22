// src/components/data/StatTile.jsx
//
// The primary interaction of the app. Previously a <div onClick>, which meant
// keyboard users could not reach or activate it at all.

import React from "react";
import { cn } from "../../utils/cn.js";
import { formatStatValue } from "../../utils/format.js";
import { statIcon } from "../../design/icons.js";

export default function StatTile({ statKey, label, value, selected, onSelect }) {
  // The icon names the CATEGORY (every receiving market is a hand), the label
  // names the market. docs/DESIGN-SYSTEM.md, "Icons".
  const Icon = statIcon(statKey);
  return (
    <button
      type="button"
      onClick={() => onSelect(statKey)}
      aria-pressed={selected}
      className={cn(
        // min-h keeps every tile the same height whether its label wraps to
        // one line or two ("REC TDS" vs "RECEIVING YARDS"), which is most of
        // what made the grid look uneven and cramped.
        "group flex min-h-[4.75rem] flex-col items-center justify-center",
        "rounded-lg border px-3 py-3.5 text-center transition-colors",
        selected
          // Tinted rather than a solid accent fill, so the number stays the
          // loudest element in the tile.
          ? "border-accent bg-accent/12"
          : "border-line bg-surface hover:border-line-strong hover:bg-elevated"
      )}
    >
      <span
        className={cn(
          "flex items-center gap-1 text-2xs font-semibold uppercase leading-tight tracking-wider",
          selected ? "text-accent-text" : "text-subtle"
        )}
      >
        <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
        {label}
      </span>
      <span className="type-stat-md mt-1.5 block text-content">
        {formatStatValue(statKey, value)}
      </span>
    </button>
  );
}
