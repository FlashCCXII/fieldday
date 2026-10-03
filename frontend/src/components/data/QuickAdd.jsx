// src/components/data/QuickAdd.jsx
//
// The one-tap "+" on a card: puts the selection on the slip, or takes it off
// if it's already there. Sits inside cards that are links, so it stops the
// click from navigating.

import React from "react";
import { Check, Plus } from "lucide-react";
import { selectionKey, useBetSlip } from "../../contexts/BetSlipContext.jsx";
import { cn } from "../../utils/cn.js";

export default function QuickAdd({ selection, label, className }) {
  const slip = useBetSlip();
  if (!selection) return null;
  const key = selectionKey(selection);
  const added = slip.has(key);
  return (
    <button
      type="button"
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        if (added) slip.remove(key);
        else slip.add(selection);
      }}
      aria-pressed={added}
      aria-label={added ? `Remove ${label} from slip` : `Add ${label} to slip`}
      title={added ? "On your slip - tap to remove" : "Add to slip"}
      className={cn(
        "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border transition-colors",
        added ? "border-accent bg-accent text-accent-fg" : "border-line bg-canvas text-muted hover:border-accent hover:text-accent-text",
        className
      )}
    >
      {added ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : <Plus className="h-3.5 w-3.5" aria-hidden="true" />}
    </button>
  );
}
