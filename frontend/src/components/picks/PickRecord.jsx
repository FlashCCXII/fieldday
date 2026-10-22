// src/components/picks/PickRecord.jsx - "71 won · 60 lost · 2 pushed" and,
// one tap away, how the picks did against our chances (item 23c).
//
// The chance-vs-result comparison is a calibration figure: honest, but not
// something to lead with, and meaningless on a handful of picks. So it's
// behind a tap, in plain words, and only once MIN_COMPARE picks have settled.
import React, { useState } from "react";
import { ChevronDown } from "lucide-react";

import { COPY } from "../../copy/index.js";
import { MIN_COMPARE } from "../../utils/pickStats.js";
import { cn } from "../../utils/cn.js";

export function RecordLine({ stats, className }) {
  if (!stats.won && !stats.lost && !stats.push && !stats.pending) return null;
  return (
    <p className={cn("tnum text-sm text-content", className)}>
      {stats.won || stats.lost || stats.push ? COPY.picks.record(stats) : null}
      {stats.pending ? (
        <span className="text-muted">{stats.won || stats.lost || stats.push ? " · " : ""}{COPY.picks.pending(stats.pending)}</span>
      ) : null}
    </p>
  );
}

export function ComparePanel({ stats }) {
  const [open, setOpen] = useState(false);
  if (stats.judged < MIN_COMPARE || stats.avg == null) return null;
  return (
    <div className="text-xs">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
              className="inline-flex items-center gap-1 font-semibold text-muted hover:text-content">
        {COPY.picks.compareTitle}
        <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", open && "rotate-180")} aria-hidden="true" />
      </button>
      {open ? (
        <div className="mt-1.5 space-y-1 rounded-lg border border-line bg-surface p-3 text-muted">
          <p className="tnum text-content">
            {COPY.picks.compare({ n: stats.judged, avg: Math.round(stats.avg), hit: Math.round(stats.hit) })}
          </p>
          <p>{COPY.picks.compareWhy}</p>
        </div>
      ) : null}
    </div>
  );
}
