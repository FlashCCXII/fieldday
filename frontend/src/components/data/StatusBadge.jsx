// src/components/data/StatusBadge.jsx
//
// A bet's status: icon + word + outcome colour. The icon is what makes won
// and lost distinguishable without telling green from red.

import React from "react";
import { STATUS } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";

const TONE = {
  positive: "bg-positive/12 text-positive border-positive/25",
  negative: "bg-negative/12 text-negative border-negative/25",
  neutral: "bg-elevated text-muted border-line",
};

export default function StatusBadge({ status, className }) {
  const s = STATUS[status] || STATUS.PENDING;
  const Icon = s.icon;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-2xs font-semibold",
        TONE[s.tone],
        className
      )}
    >
      <Icon className="h-3 w-3" aria-hidden="true" />
      {s.label}
    </span>
  );
}
