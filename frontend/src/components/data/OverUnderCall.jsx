// src/components/data/OverUnderCall.jsx
//
// Both sides, always, with the selected one emphasised.
//
// The first version showed a single percentage with an arrow, representing the
// side the MODEL favoured. That number is invariant - P(over) doesn't change
// when you tap "under" - so it sat there unchanged while the toggle moved, and
// read as though it described the selection. Tap under on a 70% over and you
// saw "70% ▲" next to your under. Exactly backwards.
//
// Showing both removes the ambiguity rather than patching it: there is no
// single number that could be misattributed, because every number is labelled
// with the side it belongs to. Colour and arrow sit inside each side's own
// block, so neither is carrying meaning by position alone.

import React from "react";
import { ArrowDown, ArrowUp, Minus } from "lucide-react";

import { cn } from "../../utils/cn.js";

function Side({ label, probability, Icon, selected, favoured, tone }) {
  return (
    <div
      className={cn(
        "flex-1 rounded-lg border px-3.5 py-3 transition-colors",
        selected
          ? tone === "positive"
            ? "border-positive bg-positive/12"
            : "border-negative bg-negative/12"
          : "border-line bg-canvas"
      )}
    >
      <div className="flex items-center gap-1.5">
        <Icon
          className={cn(
            "h-3.5 w-3.5 shrink-0",
            tone === "positive" ? "text-positive" : "text-negative"
          )}
          aria-hidden="true"
        />
        <span
          className={cn(
            "text-2xs font-semibold uppercase tracking-wider",
            selected ? "text-content" : "text-subtle"
          )}
        >
          {label}
        </span>
        {selected ? (
          <span className="ml-auto text-2xs font-medium text-muted">selected</span>
        ) : null}
      </div>

      <p
        className={cn(
          "tnum mt-1.5 text-2xl leading-none tracking-tight",
          selected ? "font-semibold" : "font-normal",
          tone === "positive" ? "text-positive" : "text-negative",
          !selected && "opacity-70"
        )}
      >
        {probability == null ? "—" : `${Math.round(probability)}%`}
      </p>

      {favoured ? (
        <p className="text-2xs text-subtle">model leans here</p>
      ) : (
        // Reserve the row so the two blocks stay the same height.
        <p className="text-2xs text-transparent" aria-hidden="true">
          &nbsp;
        </p>
      )}
    </div>
  );
}

/**
 * @param projected  projected stat value
 * @param line       the line the user entered
 * @param pOver      probability of going over that line, 0-100
 * @param selected   the side the user has chosen ("OVER" | "UNDER")
 */
export default function OverUnderCall({ projected, line, pOver, selected }) {
  if (line === null || line === undefined || line === "" || Number.isNaN(Number(line))) {
    return (
      <div className="rounded-lg border border-dashed border-line px-4 py-3 text-sm text-subtle">
        Enter a line to see the over and under chances.
      </div>
    );
  }

  const numericLine = Number(line);
  const edge = projected - numericLine;
  // A projection sitting on the line is a real outcome, not a rounding
  // artefact - whole-number lines are exactly where a push happens.
  const isPush = Math.abs(edge) < 0.05;
  const favoured = isPush ? null : edge > 0 ? "OVER" : "UNDER";
  const pUnder = pOver == null ? null : 100 - pOver;

  return (
    <div className="space-y-2">
      <div className="flex gap-2.5">
        <Side
          label={`Over ${numericLine}`}
          probability={pOver}
          Icon={ArrowUp}
          tone="positive"
          selected={selected === "OVER"}
          favoured={favoured === "OVER"}
        />
        <Side
          label={`Under ${numericLine}`}
          probability={pUnder}
          Icon={ArrowDown}
          tone="negative"
          selected={selected === "UNDER"}
          favoured={favoured === "UNDER"}
        />
      </div>

      <p className="tnum flex items-center gap-1.5 px-1 text-xs text-muted">
        {isPush ? (
          <>
            <Minus className="h-3 w-3 shrink-0" aria-hidden="true" />
            Projected {projected?.toFixed(1)} — sitting on the line, no edge either way
          </>
        ) : (
          <>
            Projected {projected?.toFixed(1)} · {edge > 0 ? "+" : ""}
            {edge.toFixed(1)} vs the line
          </>
        )}
      </p>
    </div>
  );
}
