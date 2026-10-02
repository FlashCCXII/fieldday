// src/components/data/ConsistencyBadge.jsx
//
// How steady this player's line is for this market (backend core/consistency.py).
// Shown beside a probability so "70%" next to Low reads differently from 70%
// next to High. The probability already accounts for volatility - this makes
// it visible, it doesn't change it. Renders nothing when the API sends no
// rating, which is the case for every market the backtest hasn't validated.

import React from "react";
import { cn } from "../../utils/cn.js";

const STYLE = {
  high: { bars: 3, short: "Steady" },
  medium: { bars: 2, short: "Medium" },
  low: { bars: 1, short: "Volatile" },
};

export default function ConsistencyBadge({ consistency, compact = false, className }) {
  const s = consistency ? STYLE[consistency.level] : null;
  if (!s) return null;
  const title = consistency.level === "high" ? "Steady: this player's numbers don't swing much game to game."
    : consistency.level === "low" ? "Volatile: big games and quiet games - riskier at any line."
    : "Middle of the pack for game-to-game swings.";
  return (
    <span className={cn("inline-flex items-center gap-1 text-2xs text-muted", className)} title={title}>
      <span className="inline-flex items-end gap-px" aria-hidden="true">
        {[1, 2, 3].map((i) => (
          <span key={i} className={cn("w-[3px] rounded-sm", i <= s.bars ? "bg-content/60" : "bg-content/15")}
                style={{ height: `${4 + i * 2}px` }} />
        ))}
      </span>
      <span>{compact ? s.short : consistency.label}</span>
      <span className="sr-only">{title}</span>
    </span>
  );
}
