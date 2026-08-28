// src/components/ui/Badge.jsx
import React from "react";
import { cn } from "../../utils/cn.js";

const TONES = {
  neutral: "bg-elevated text-muted border-line",
  positive: "bg-positive/12 text-positive border-positive/25",
  negative: "bg-negative/12 text-negative border-negative/25",
  warning: "bg-warning/12 text-warning border-warning/25",
  accent: "bg-accent/12 text-accent-text border-accent/25",
};

export default function Badge({ tone = "neutral", className, children }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-2xs font-semibold",
        TONES[tone],
        className
      )}
    >
      {children}
    </span>
  );
}
