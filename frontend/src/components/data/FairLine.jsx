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

export default function FairLine({ market, fairLine, mean, onUse, isCurrent, source, modelEstimate }) {
  if (fairLine == null) return null;
  // Game markets say where the number came from. "market": the posted line,
  // which the game-lines backtest showed the model can't beat - so it's the
  // headline and the model's own figure is shown second, labelled.
  const isMarket = source === "market";
  const title = isMarket ? "Market line" : source === "model" ? "Model line" : "Fair line";
  return (
    <div className="flex items-end justify-between gap-4 rounded-lg border border-line bg-surface px-4 py-3">
      <div>
        <p className="type-overline">{title}</p>
        <p className="type-stat-xl text-content">{isSpread(market) ? formatBookSpread(fairLine) : fairLine}</p>
        <p className="tnum text-xs text-muted">
          {isMarket ? (
            <>
              Posted line
              {modelEstimate != null ? (
                <> · our model: {isSpread(market) ? formatBookSpread(modelEstimate) : formatStatValue(market, modelEstimate)}</>
              ) : null}
            </>
          ) : source === "model" ? (
            <>No line posted yet - our model's number</>
          ) : (
            <>
              Even odds either side
              {mean != null ? <> · average {formatStatValue(market, mean)}</> : null}
            </>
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
