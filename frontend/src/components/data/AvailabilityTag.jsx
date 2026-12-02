// src/components/data/AvailabilityTag.jsx - a player's injury status as a
// short label in pen (item 27d, DESIGN.md "Cautions"): red when he's out (or
// close to it), the caution colour while it's uncertain, muted for probable.
// No pill. `waiting` adds "Waiting on news" for picks held back until the
// status settles.
import React from "react";

import { COPY } from "../../copy/index.js";
import { cn } from "../../utils/cn.js";
import { tone } from "../../utils/availability.js";

export default function AvailabilityTag({ status, waiting = false, className }) {
  if (!status) return null;
  const t = tone(status);
  const label = status === "Out last week" ? "Out" : status;
  return (
    <span className={cn("inline-flex shrink-0 items-baseline gap-1.5 text-xs font-bold",
                        t === "out" ? "text-negative" : t === "uncertain" ? "text-warning" : "text-muted",
                        className)}>
      {label}
      {waiting ? <span className="font-medium">{COPY.availability.waiting}</span> : null}
    </span>
  );
}
