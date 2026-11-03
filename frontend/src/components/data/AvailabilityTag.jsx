// src/components/data/AvailabilityTag.jsx - a player's injury status as a
// small pill (item 27d). Red when he's out (or close to it), amber while it's
// uncertain, grey for probable. `waiting` adds "Waiting on news" for picks
// held back until the status settles.
import React from "react";

import { COPY } from "../../copy/index.js";
import { cn } from "../../utils/cn.js";
import { tone } from "../../utils/availability.js";

export default function AvailabilityTag({ status, waiting = false, className }) {
  if (!status) return null;
  const t = tone(status);
  const label = status === "Out last week" ? "Out" : status;
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-2xs font-bold uppercase",
                        t === "out" ? "bg-negative/15 text-negative" : t === "uncertain" ? "bg-warning/15 text-warning" : "bg-elevated text-muted",
                        className)}>
      {label}
      {waiting ? <span className="font-semibold normal-case">· {COPY.availability.waiting}</span> : null}
    </span>
  );
}
