// src/components/data/PostedLines.jsx
//
// The lines books and DFS apps have actually posted for this market (backend
// odds/, from The Odds API). Tap one to price it. Our probability is the
// model's chance AT that line - the posted number itself says nothing about
// which side is good. Renders nothing when no line is posted or fetched.

import React from "react";
import { cn } from "../../utils/cn.js";

function ago(iso) {
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return null;
  const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (mins < 60) return `${mins}m ago`;
  const h = Math.round(mins / 60);
  return h < 48 ? `${h}h ago` : `${Math.round(h / 24)}d ago`;
}

export default function PostedLines({ lines, current, onUse, className }) {
  if (!lines?.length) return null;
  const newest = lines.map((l) => l.fetched_at).sort().at(-1);
  return (
    <div className={className}>
      <p className="mb-1.5 flex items-baseline justify-between gap-2 text-sm font-medium text-muted">
        <span>Posted lines</span>
        {newest ? <span className="type-agate">updated {ago(newest)}</span> : null}
      </p>
      <div className="flex flex-wrap gap-1.5">
        {lines.map((l) => {
          const active = current != null && Number(current) === Number(l.line);
          return (
            <button
              key={l.book}
              type="button"
              onClick={() => onUse(String(l.line))}
              aria-pressed={active}
              className={cn(
                "min-h-9 rounded border px-2.5 text-sm transition-colors",
                active ? "border-content bg-content text-canvas" : "border-content text-content hover:bg-elevated"
              )}
            >
              <span>{l.book_name}</span>{" "}
              <span className="font-mono font-semibold tnum">{l.line}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
