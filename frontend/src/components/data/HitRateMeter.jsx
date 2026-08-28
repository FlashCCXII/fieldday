// src/components/data/HitRateMeter.jsx
//
// Leads with the percentage and encodes it proportionally, instead of three
// stacked lines of text with no visual weight.

import React from "react";
import Badge from "../ui/Badge.jsx";
import { cn } from "../../utils/cn.js";

function toneFor(percentage) {
  if (percentage >= 60) return "positive";
  if (percentage >= 40) return "warning";
  return "negative";
}

export default function HitRateMeter({ likelihood, lineLabel }) {
  if (!likelihood) return null;

  const pct = Number(likelihood.percentage) || 0;
  const tone = toneFor(pct);
  const textColor = {
    positive: "text-positive",
    warning: "text-warning",
    negative: "text-negative",
  }[tone];
  const barColor = {
    positive: "bg-positive",
    warning: "bg-warning",
    negative: "bg-negative",
  }[tone];

  return (
    <div>
      <p className="mb-2.5 text-2xs font-semibold uppercase tracking-wider text-subtle">
        Hit rate{lineLabel ? ` — ${lineLabel}` : ""}
      </p>
      <div className="flex items-center gap-3.5">
        <span className={cn("tnum text-3xl font-semibold leading-none tracking-tight", textColor)}>
          {pct}%
        </span>
        <div className="flex-1">
          <div
            className="h-1.5 overflow-hidden rounded-full bg-elevated"
            role="meter"
            aria-valuenow={pct}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-label={`Hit rate ${pct} percent, ${likelihood.text}`}
          >
            <div className={cn("h-full rounded-full transition-all", barColor)} style={{ width: `${pct}%` }} />
          </div>
          <div className="mt-1.5">
            <Badge tone={tone}>{likelihood.text}</Badge>
          </div>
        </div>
      </div>
    </div>
  );
}
