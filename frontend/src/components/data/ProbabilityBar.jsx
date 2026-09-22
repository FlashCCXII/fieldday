// src/components/data/ProbabilityBar.jsx
//
// A thin bar showing the model's probability for a side, in that side's
// direction colour, with a tick at 50% so "barely favoured" and "strongly
// favoured" look different.

import React from "react";
import { cn } from "../../utils/cn.js";

export default function ProbabilityBar({ value, direction = "OVER", className }) {
  const pct = Math.max(0, Math.min(100, Number(value) || 0));
  return (
    <div
      className={cn("relative h-1.5 w-full overflow-hidden rounded-full bg-line", className)}
      role="meter"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(pct)}
      aria-label={`${Math.round(pct)}% model probability`}
    >
      <div
        className={cn("h-full rounded-full", direction === "UNDER" ? "bg-under" : "bg-over")}
        style={{ width: `${pct}%` }}
      />
      <div className="absolute inset-y-0 left-1/2 w-px bg-canvas/80" aria-hidden="true" />
    </div>
  );
}
