// src/components/data/LineStepper.jsx
//
// − [line] +  - the one line input in the app (overlay, projection page, slip).
//
// With a ladder the steps move between HALF-POINT lines (57.5 -> 58.5), which
// is how props are posted, avoids pushes on integer stats, and lands on a rung
// the client already has - so the probability updates with no request. Typing
// any other number still works; it's just priced by the server instead.
//
// Without a ladder (team markets, anytime TD) it steps by 0.5 as before.

import React from "react";
import { Minus, Plus } from "lucide-react";
import { cn } from "../../utils/cn.js";
import { nextLine } from "../../utils/lines.js";

export default function LineStepper({
  id,
  value,
  onChange,
  ladder,
  allowNegative = false,
  size = "md",
  label,
  invalid,
  className,
}) {
  const sm = size === "sm";
  // 44px targets at the normal size (DESIGN.md, "Accessibility").
  const btn = cn("inline-flex items-center justify-center text-content hover:bg-elevated", sm ? "h-9 w-9" : "h-11 w-11");
  const step = ladder ? ladder.step : 0.5;
  return (
    <div className={cn("inline-flex items-center overflow-hidden rounded border border-content bg-canvas", className)}>
      <button type="button" className={btn}
              onClick={() => onChange(nextLine(value, -1, { ladder, allowNegative }))}
              aria-label={`Lower the line${ladder ? "" : ` by ${step}`}`}>
        <Minus className={sm ? "h-3.5 w-3.5" : "h-4 w-4"} aria-hidden="true" />
      </button>
      {label ? <label htmlFor={id} className="sr-only">{label}</label> : null}
      <input
        id={id}
        type="number"
        step="0.5"
        inputMode="decimal"
        value={value}
        placeholder="Line"
        aria-invalid={invalid || undefined}
        onChange={(e) => onChange(e.target.value)}
        className={cn(
          "border-x border-content bg-transparent text-center font-mono font-semibold tnum text-content",
          "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
          "[appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none",
          // 16px text, so phones don't zoom in when it's focused.
          sm ? "h-9 w-16 text-base" : "h-11 w-24 text-base",
          invalid && "text-negative"
        )}
      />
      <button type="button" className={btn}
              onClick={() => onChange(nextLine(value, 1, { ladder, allowNegative }))}
              aria-label={`Raise the line${ladder ? "" : ` by ${step}`}`}>
        <Plus className={sm ? "h-3.5 w-3.5" : "h-4 w-4"} aria-hidden="true" />
      </button>
    </div>
  );
}
