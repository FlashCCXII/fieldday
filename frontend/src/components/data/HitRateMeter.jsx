// src/components/data/HitRateMeter.jsx
//
// The model's probability for the chosen side, as a number and a bar.
//
// Coloured by DIRECTION (teal over, orange under), not by strength. It used to
// go green above 60% and red below 40%, which put outcome colours - reserved
// for won/lost (docs/DESIGN-SYSTEM.md, "Colour") - on something that hasn't
// happened yet, and read "red" as "this bet lost".

import React from "react";
import ProbabilityBar from "./ProbabilityBar.jsx";
import { DIRECTION_CLASSES } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";

export default function HitRateMeter({ likelihood, lineLabel, direction = "OVER" }) {
  if (!likelihood) return null;
  const pct = Number(likelihood.percentage) || 0;
  const tone = DIRECTION_CLASSES[direction] || DIRECTION_CLASSES.OVER;

  return (
    <div>
      <p className="type-overline mb-2">Model probability{lineLabel ? ` — ${lineLabel}` : ""}</p>
      <div className="flex items-center gap-3.5">
        <span className={cn("type-stat-lg", tone.text)}>{pct}%</span>
        <div className="flex-1">
          <ProbabilityBar value={pct} direction={direction} />
          <p className="mt-1.5 text-xs text-muted">{likelihood.text}</p>
        </div>
      </div>
    </div>
  );
}
