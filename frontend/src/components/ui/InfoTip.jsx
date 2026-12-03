// src/components/ui/InfoTip.jsx - a "?" that explains one plain-language term
// from the glossary (copy/index.js GLOSSARY, item 23g). Tap to open, tap
// again (or anywhere else) to close.
import React, { useEffect, useRef, useState } from "react";
import { HelpCircle } from "lucide-react";
import { GLOSSARY } from "../../copy/index.js";

export default function InfoTip({ term }) {
  const g = GLOSSARY[term];
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);
  if (!g?.help) return null;
  return (
    <span ref={ref} className="relative inline-flex align-middle">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-label={`What is "${g.label}"?`}
              className="ml-1 text-subtle hover:text-content">
        <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      {open ? (
        <span role="tooltip" className="absolute left-0 top-5 z-30 w-56 rounded border border-line bg-surface p-2 shadow-overlay text-xs font-normal normal-case tracking-normal text-muted shadow-lg">
          {g.help}
        </span>
      ) : null}
    </span>
  );
}
