// src/components/data/RangeBar.jsx
//
// Turns bust / projected / boom from three unrelated numbers into a single
// comparative visual, and places the user's betting line inside that range so
// "is my line reachable?" is answerable at a glance.

import React from "react";
import { formatNumber } from "../../utils/format.js";
import { COPY, GLOSSARY } from "../../copy/index.js";

const clampPct = (n) => Math.max(0, Math.min(100, n));

export default function RangeBar({ lower, upper, projected, line, label }) {
  const lo = Number(lower);
  const hi = Number(upper);
  const mid = Number(projected);
  const hasRange = [lo, hi, mid].every((n) => !Number.isNaN(n)) && hi > lo;

  // Pad the visual range so the endpoints aren't flush against the track ends.
  const span = hasRange ? hi - lo : 0;
  const padded = { min: lo - span * 0.15, max: hi + span * 0.15 };
  const toPct = (v) => clampPct(((v - padded.min) / (padded.max - padded.min)) * 100);

  const projPct = hasRange ? toPct(mid) : 50;
  const linePct = hasRange && line !== "" && line !== null && !Number.isNaN(Number(line))
    ? toPct(Number(line))
    : null;

  return (
    <div>
      {label ? (
        <p className="mb-2 text-2xs font-semibold uppercase tracking-wider text-subtle">{label}</p>
      ) : null}

      <div className="relative mt-8 h-1.5 rounded-full bg-elevated">
        {hasRange ? (
          <div
            className="absolute inset-y-0 rounded-full opacity-60 dark:opacity-50"
            style={{
              left: `${toPct(lo)}%`,
              right: `${100 - toPct(hi)}%`,
              backgroundImage:
                "linear-gradient(90deg, rgb(var(--fd-negative)) 0%, rgb(var(--fd-subtle)) 50%, rgb(var(--fd-positive)) 100%)",
            }}
          />
        ) : null}

        {/* Projected value marker */}
        <div
          className="absolute -top-7 -translate-x-1/2 whitespace-nowrap"
          style={{ left: `${projPct}%` }}
        >
          <span className="tnum text-xl font-semibold tracking-tight text-content">
            {formatNumber(mid)}
          </span>
        </div>
        <div
          className="absolute -top-1.5 h-4.5 w-0.5 -translate-x-1/2 rounded-full bg-content"
          style={{ left: `${projPct}%`, height: "1.125rem" }}
        />

        {/* Betting line marker */}
        {linePct !== null ? (
          <div
            className="absolute -top-1 w-0.5 -translate-x-1/2 rounded-full bg-accent"
            style={{ left: `${linePct}%`, height: "0.875rem" }}
            title={`Your line: ${line}`}
          />
        ) : null}
      </div>

      <div className="mt-2 flex justify-between text-xs font-medium">
        <span className="tnum text-negative">{GLOSSARY.bust.label}: {formatNumber(lo)}</span>
        <span className="tnum text-positive">{GLOSSARY.boom.label}: {formatNumber(hi)}</span>
      </div>

      <p className="sr-only">
        Projected {formatNumber(mid)}, ranging from {formatNumber(lo)} at the low end to{" "}
        {formatNumber(hi)} at the high end.
        {linePct !== null ? COPY.misc.yourLine(line) : ""}
      </p>
    </div>
  );
}
