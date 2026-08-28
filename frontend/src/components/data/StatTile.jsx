// src/components/data/StatTile.jsx
//
// The primary interaction of the app. Previously a <div onClick>, which meant
// keyboard users could not reach or activate it at all.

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
        "group rounded-lg border px-2.5 py-2.5 text-center transition-colors",
        selected
          // Tinted rather than a solid accent fill, so the number stays the
          // loudest element in the tile.
          ? "border-accent bg-accent/12"
          : "border-line bg-surface hover:border-line-strong hover:bg-elevated"
      )}
    >
      <span
        className={cn(
          "block text-2xs font-semibold uppercase tracking-wider",
          selected ? "text-accent-text" : "text-subtle"
        )}
      >
        {label}
      </span>
      <span className="tnum mt-0.5 block text-lg font-semibold tracking-tight text-content">
        {formatStatValue(statKey, value)}
      </span>
    </button>
  );
}
