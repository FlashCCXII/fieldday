// src/components/ui/Modal.jsx
//
// Accessible dialog. The previous AuthModal had none of this: no role, no focus
// trap, no Escape handling, no focus restore, and the page behind it stayed
// scrollable.

import React, { useCallback, useEffect, useRef } from "react";
import { X } from "lucide-react";
import { cn } from "../../utils/cn.js";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea, input:not([type="hidden"]), select, [tabindex]:not([tabindex="-1"])';

export default function Modal({ open, onClose, title, description, children, className, bodyClassName = "p-5", leading = null }) {
  const panelRef = useRef(null);
  const previouslyFocused = useRef(null);

  const handleKeyDown = useCallback(
    (event) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
        return;
      }
      if (event.key !== "Tab") return;

      const nodes = panelRef.current?.querySelectorAll(FOCUSABLE);
      if (!nodes?.length) return;
      const first = nodes[0];
      const last = nodes[nodes.length - 1];

      // Cycle focus inside the dialog instead of escaping to the page behind it.
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    },
    [onClose]
  );

  useEffect(() => {
    if (!open) return undefined;

    previouslyFocused.current = document.activeElement;
    const { overflow } = document.body.style;
    document.body.style.overflow = "hidden";

    const firstField = panelRef.current?.querySelector(FOCUSABLE);
    firstField?.focus();

    return () => {
      document.body.style.overflow = overflow;
      // Return focus to whatever opened the dialog.
      previouslyFocused.current?.focus?.();
    };
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 p-0 backdrop-blur-sm sm:items-center sm:p-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onKeyDown={handleKeyDown}
        className={cn(
          "relative flex w-full flex-col animate-fade-in rounded-t-2xl border border-line bg-surface shadow-2xl",
          // Cap the height and let the body scroll. Without this a tall dialog
          // just runs off the bottom of a phone - and the projection panel got
          // taller when its tiles did.
          "max-h-[90dvh] sm:max-h-[88vh]",
          "sm:max-w-md sm:rounded-card",
          className
        )}
      >
        <div className="flex shrink-0 items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div className="flex min-w-0 items-center gap-3">
            {leading}
            <div className="min-w-0">
              <h2 className="truncate text-base font-semibold tracking-tight text-content">{title}</h2>
              {description ? <p className="mt-0.5 truncate text-sm text-muted">{description}</p> : null}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="-mr-1 -mt-1 rounded-lg p-1.5 text-subtle transition-colors hover:bg-elevated hover:text-content"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        {/* Scrolls on its own so the header and close button stay reachable. */}
        <div className={cn("min-h-0 flex-1 overflow-y-auto", bodyClassName)}>{children}</div>
      </div>
    </div>
  );
}
