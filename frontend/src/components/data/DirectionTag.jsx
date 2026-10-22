// src/components/data/DirectionTag.jsx
//
// Over / under, in the direction colours (teal / orange) with an arrow.
// docs/DESIGN-SYSTEM.md, "Colour": direction is neither good nor bad, so it
// never uses the outcome green/red.

import React from "react";
import { DIRECTION, DIRECTION_CLASSES } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";


/**
 * "▲ O 52.5 · 62%". `line` and `probability` are optional; `short` uses O/U.
 */
export default function DirectionTag({ direction, line, probability, short = true, size = "sm", labels, className }) {
  const d = DIRECTION[direction] || DIRECTION.OVER;
  const c = DIRECTION_CLASSES[direction] || DIRECTION_CLASSES.OVER;
  const Icon = d.icon;
  return (
    <span
      className={cn(
        "tnum inline-flex items-center gap-1 rounded-md font-semibold",
        size === "lg" ? "px-2.5 py-1 text-sm" : "px-1.5 py-0.5 text-xs",
        c.soft,
        className
      )}
    >
      <Icon className={size === "lg" ? "h-4 w-4" : "h-3 w-3"} aria-hidden="true" />
      <span>
        {labels ? labels[short ? `${direction}_SHORT` : direction] ?? d.label : short ? d.short : d.label}
        {line != null ? ` ${line}` : ""}
      </span>
      {probability != null ? <span className="opacity-80">· {Math.round(probability)}%</span> : null}
    </span>
  );
}

/** Two-way Over/Under control, used by the overlay and the slip. */
export function DirectionToggle({ value, onChange, size = "md", labelledBy, labels }) {
  return (
    <div
      role="radiogroup"
      aria-labelledby={labelledBy}
      aria-label={labelledBy ? undefined : COPY.misc.pickSide}
      className="inline-flex gap-0.5 rounded-lg border border-line bg-canvas p-0.5"
    >
      {["OVER", "UNDER"].map((side) => {
        const d = DIRECTION[side];
        const Icon = d.icon;
        const active = value === side;
        return (
          <button
            key={side}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(side)}
            className={cn(
              "inline-flex items-center gap-1 rounded-md font-semibold transition-colors",
              size === "sm" ? "px-2 py-1 text-2xs" : "px-3.5 py-1.5 text-sm",
              active ? DIRECTION_CLASSES[side].solid : "text-subtle hover:text-content"
            )}
          >
            <Icon className={size === "sm" ? "h-3 w-3" : "h-3.5 w-3.5"} aria-hidden="true" />
            {labels ? labels[size === "sm" ? `${side}_SHORT` : side] : size === "sm" ? d.short : d.label}
          </button>
        );
      })}
    </div>
  );
}
