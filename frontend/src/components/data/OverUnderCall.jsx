// src/components/data/OverUnderCall.jsx
//
// The piece that was missing: given a line, which side does the model take?
//
// Everything else on the projection view answers "how much" - projected 71.3,
// range 54 to 88, 64% likelihood. None of that says OVER or UNDER against the
// number in front of you, so the user was doing that subtraction in their head
// and the app was stopping one step short of the actual decision.

import React from "react";
import { ArrowDown, ArrowUp, Minus } from "lucide-react";

import { cn } from "../../utils/cn.js";

/**
 * @param projected  the projected stat value
 * @param line       the line the user entered (number)
 * @param pOver      probability the result goes over that line, 0-100
 * @param selected   the side the user currently has chosen ("OVER" | "UNDER")
 */
export default function OverUnderCall({ projected, line, pOver, selected }) {
  if (line === null || line === undefined || line === "" || Number.isNaN(Number(line))) {
    return (
      <div className="rounded-lg border border-dashed border-line px-4 py-3 text-sm text-subtle">
        Enter a line to see which side the projection favours.
      </div>
    );
  }

  const numericLine = Number(line);
  const edge = projected - numericLine;
  // A projection sitting exactly on the line is a real outcome, not a rounding
  // artefact - whole-number lines are common and this is where a push happens.
  const isPush = Math.abs(edge) < 0.05;
  const lean = edge > 0 ? "OVER" : "UNDER";

  const leanProbability = pOver == null ? null : lean === "OVER" ? pOver : 100 - pOver;
  const disagrees = !isPush && selected && selected !== lean;

  const tone = isPush
    ? { text: "text-muted", border: "border-line", bg: "bg-elevated", Icon: Minus }
    : lean === "OVER"
      ? { text: "text-positive", border: "border-positive/30", bg: "bg-positive/10", Icon: ArrowUp }
      : { text: "text-negative", border: "border-negative/30", bg: "bg-negative/10", Icon: ArrowDown };

  const { Icon } = tone;

  return (
    <div className={cn("rounded-lg border px-4 py-3", tone.border, tone.bg)}>
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <Icon className={cn("h-5 w-5 shrink-0", tone.text)} aria-hidden="true" />
          <div>
            <p className={cn("text-base font-semibold tracking-tight", tone.text)}>
              {isPush ? "No edge" : `${lean === "OVER" ? "Over" : "Under"} ${numericLine}`}
            </p>
            <p className="tnum mt-0.5 text-xs text-muted">
              Projected {projected?.toFixed(1)}
              {!isPush ? (
                <>
                  {" "}
                  · {edge > 0 ? "+" : ""}
                  {edge.toFixed(1)} vs the line
                </>
              ) : (
                " · sitting on the line"
              )}
            </p>
          </div>
        </div>

        {leanProbability != null ? (
          <div className="shrink-0 text-right">
            <p className={cn("tnum text-xl font-semibold tracking-tight", tone.text)}>
              {Math.round(leanProbability)}%
            </p>
            <p className="text-2xs uppercase tracking-wider text-subtle">likelihood</p>
          </div>
        ) : null}
      </div>

      {disagrees ? (
        // Said plainly rather than hidden: the user is free to take the other
        // side, but they should know they're doing it.
        <p className="mt-2.5 border-t border-current/15 pt-2 text-xs text-muted">
          You have <span className="font-medium text-content">{selected}</span> selected — the
          projection leans the other way.
        </p>
      ) : null}
    </div>
  );
}
