// src/components/ui/EmptyState.jsx
import React from "react";
import { cn } from "../../utils/cn.js";

// DESIGN.md, "Empty states and errors": one plain sentence saying what's
// missing and what to do next, under a rule. No icons or illustrations; the
// `icon` prop is accepted and ignored so existing callers don't change.
export default function EmptyState({ title, description, action, tone = "neutral", className }) {
  return (
    <div className={cn("space-y-1 border-t-[1.5px] border-line-strong py-4", className)}>
      <p className={cn("type-row", tone === "negative" && "text-negative")}>{title}</p>
      {description ? <p className="type-body max-w-prose text-sm">{description}</p> : null}
      {action ? <div className="pt-2">{action}</div> : null}
    </div>
  );
}
