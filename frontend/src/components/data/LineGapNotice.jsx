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
  if (compact) {
    return (
      <p role="status" data-testid="line-gap" className={cn("text-2xs font-medium text-warning", className)}>
        {text}
      </p>
    );
  }
  return (
    <div role="status" data-testid="line-gap"
         className={cn("flex items-start gap-2 rounded-lg border px-3 py-2 text-xs",
                       level === "major" ? "border-negative/40 bg-negative/10 text-negative"
                                         : "border-warning/40 bg-warning/10 text-warning", className)}>
      <span aria-hidden="true" className="mt-px font-bold leading-none">!</span>
      <p>{text}</p>
    </div>
  );
}
