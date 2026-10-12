// src/components/data/FairLine.jsx
//
// The headline number for a market: the FAIR LINE, with the average second.
//
// It used to be the average. For a right-skewed stat the average sits above
// the typical game - a few big games pull it up - so "projects 62" appeared
// next to "63% under 62", which reads as the app contradicting itself. The
// fair line is the half-point line the model calls a coin flip: the number a
// book would post if it agreed with us. See core/projection_math.py.

import React from "react";
import { formatStatValue } from "../../utils/format.js";
import { formatBookSpread, isSpread } from "../../utils/spread.js";

export default function FairLine({ market, fairLine, mean, onUse, isCurrent, source, modelEstimate, marketLine }) {
  if (fairLine == null) return null;
  const fmt = (v) => (isSpread(market) ? formatBookSpread(v) : formatStatValue(market, v));
  // Game markets (spread/total): "market" = centred on the posted line;
  // "model" = centred on our projection, posted line shown beside it.
  const isMarket = source === "market";
  const title = isMarket ? "Posted line" : "Projected line";
  return (
    <div className="flex items-end justify-between gap-4 rounded-lg border border-line bg-surface px-4 py-3">
      <div>
        <p className="type-overline">{title}</p>
        <p className="type-stat-xl text-content">{isSpread(market) ? formatBookSpread(fairLine) : fairLine}</p>
        <p className="tnum text-xs text-muted">
          {isMarket ? (
            modelEstimate != null ? <>We project {fmt(modelEstimate)}</> : null
          ) : source === "model" ? (
            marketLine != null ? <>Posted: {fmt(marketLine)}</> : <>No line posted yet</>
          ) : (
            <>50/50 either side{mean != null ? <> · avg {formatStatValue(market, mean)}</> : null}</>
          )}
        </p>
      </div>
      {onUse && !isCurrent ? (
        <button type="button" onClick={() => onUse(String(fairLine))}
                className="rounded-md px-2 py-1 text-xs font-medium text-accent-text hover:bg-elevated">
          Use this line
        </button>
      ) : null}
    </div>
  );
}
