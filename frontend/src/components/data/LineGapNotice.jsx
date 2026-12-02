// A caution when our projection is far from the book's posted line. A big gap
// usually means the book knows something we don't (a new starter, an injury,
// the weather), so the pick deserves a second look. See utils/lineGap.js.
import React from "react";
import { COPY } from "../../copy/index.js";
import { lineGap } from "../../utils/lineGap.js";
import { cn } from "../../utils/cn.js";

export default function LineGapNotice({ projected, postedLine, sd = null, compact = false, className = "" }) {
  const level = lineGap(projected, postedLine, sd);
  if (!level) return null;
  const text = COPY.lineGap[level];
  // DESIGN.md, "Cautions": a label in the caution colour with an
  // exclamation mark, never a full-width coloured box.
  return (
    <p role="status" data-testid="line-gap"
       className={cn("flex items-baseline gap-1.5 font-medium text-warning", compact ? "text-xs" : "text-sm", className)}>
      <span aria-hidden="true" className="font-mono font-bold">!</span>
      <span>{text}</span>
    </p>
  );
}
