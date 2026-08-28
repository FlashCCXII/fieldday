// src/components/ui/EmptyState.jsx
import React from "react";
import { cn } from "../../utils/cn.js";

export default function EmptyState({ icon: Icon, title, description, action, tone = "neutral", className }) {
  return (
    <div className={cn("flex flex-col items-center px-6 py-12 text-center", className)}>
      {Icon ? (
        <div
          className={cn(
            "mb-3 flex h-10 w-10 items-center justify-center rounded-full",
            tone === "negative" ? "bg-negative/12 text-negative" : "bg-elevated text-subtle"
          )}
        >
          <Icon className="h-5 w-5" aria-hidden="true" />
        </div>
      ) : null}
      <p className="text-sm font-medium text-content">{title}</p>
      {description ? (
        <p className="mt-1 max-w-sm text-sm text-muted">{description}</p>
      ) : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}
