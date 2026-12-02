// src/components/data/StatusBadge.jsx
//
// A bet's status: icon + word + outcome colour. The icon is what makes won
// and lost distinguishable without telling green from red.

import React from "react";
import { Check, Minus, X } from "lucide-react";
import { STATUS } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";

// DESIGN.md, "Results": won is a Pen Green check, lost a Pen Red cross, push
// or void an Ink dash, pending the word in `subtle`. Always with the word.
const MARK = {
  WON: { icon: Check, cls: "text-positive" },
  LOST: { icon: X, cls: "text-negative" },
  PUSH: { icon: Minus, cls: "text-content" },
  VOID: { icon: Minus, cls: "text-content" },
  PENDING: { icon: null, cls: "text-subtle font-medium" },
};

export default function StatusBadge({ status, className }) {
  const s = STATUS[status] || STATUS.PENDING;
  const m = MARK[status] || MARK.PENDING;
  const Icon = m.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 text-sm font-semibold", m.cls, className)}>
      {Icon ? <Icon className="h-4 w-4" strokeWidth={2.5} aria-hidden="true" /> : null}
      {s.label}
    </span>
  );
}
