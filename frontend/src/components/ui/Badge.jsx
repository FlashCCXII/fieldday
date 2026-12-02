// src/components/ui/Badge.jsx
import React from "react";
import { cn } from "../../utils/cn.js";

// Square and outlined, no tinted fill (DESIGN.md: color is pen work).
const TONES = {
  neutral: "text-muted border-line",
  positive: "text-positive border-positive",
  negative: "text-negative border-negative",
  warning: "text-warning border-warning",
  accent: "text-accent-text border-accent",
};

export default function Badge({ tone = "neutral", className, children }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-sm border px-1.5 text-xs font-semibold",
        TONES[tone],
        className
      )}
    >
      {children}
    </span>
  );
}
