// src/components/data/DirectionTag.jsx
//
// Over / under as the sheet writes it (DESIGN.md, "Color"): pen green for
// over, pen red for under, and always the letter, so colour is never the only
// cue. "o44.5" short, "Over 44.5" long.

import React from "react";
import { DIRECTION, DIRECTION_CLASSES } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";
import { COPY } from "../../copy/index.js";


/**
 * "o52.5 62%". `line` and `probability` are optional. `labels` (team
 * markets: "Yes"/"No", a team name) replaces the letter with a word.
 */
export default function DirectionTag({ direction, line, probability, short = true, size = "sm", labels, className }) {
  const d = DIRECTION[direction] || DIRECTION.OVER;
  const c = DIRECTION_CLASSES[direction] || DIRECTION_CLASSES.OVER;
  const word = labels ? labels[short ? `${direction}_SHORT` : direction] ?? d.label : null;
  const text = word != null
    ? `${word}${line != null ? ` ${line}` : ""}`
    : short ? `${d.short.toLowerCase()}${line ?? ""}` : `${d.label}${line != null ? ` ${line}` : ""}`;
  return (
    <span className={cn("tnum inline-flex items-baseline gap-1.5 whitespace-nowrap font-mono font-semibold",
                         size === "lg" ? "text-base" : "text-sm", c.text, className)}>
      <span>{text}</span>
      {probability != null ? <span className="font-normal text-muted">{Math.round(probability)}%</span> : null}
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
      className="inline-flex overflow-hidden rounded border border-content"
    >
      {["OVER", "UNDER"].map((side) => {
        const d = DIRECTION[side];
        const active = value === side;
        return (
          <button
            key={side}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(side)}
            className={cn(
              "inline-flex items-center font-semibold transition-colors",
              side === "UNDER" && "border-l border-content",
              size === "sm" ? "min-h-8 px-2.5 text-xs" : "min-h-10 px-4 text-sm",
              active ? DIRECTION_CLASSES[side].solid : "text-subtle hover:text-content"
            )}
          >
            {labels ? labels[size === "sm" ? `${side}_SHORT` : side] : size === "sm" ? d.short : d.label}
          </button>
        );
      })}
    </div>
  );
}
