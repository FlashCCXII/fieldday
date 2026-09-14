// src/components/matchup/BetSlip.jsx
//
// The accumulating slip. Selections from several players across one matchup
// gather here, get a line and a side, and are submitted together.

import React from "react";
import { Trash2, X } from "lucide-react";

import Button from "../ui/Button.jsx";
import { cn } from "../../utils/cn.js";

function DirectionToggle({ value, onChange, disabled, labelledBy }) {
  return (
    <div
      role="radiogroup"
      aria-labelledby={labelledBy}
      className="flex gap-0.5 rounded-md border border-line bg-canvas p-0.5"
    >
      {["OVER", "UNDER"].map((side) => (
        <button
          key={side}
          type="button"
          role="radio"
          aria-checked={value === side}
          disabled={disabled}
          onClick={() => onChange(side)}
          className={cn(
            "rounded px-2 py-1 text-2xs font-semibold uppercase transition-colors",
            value === side
              ? side === "OVER"
                ? "bg-positive/15 text-positive"
                : "bg-negative/15 text-negative"
              : "text-subtle hover:text-content"
          )}
        >
          {side}
        </button>
      ))}
    </div>
  );
}

function SlipRow({ selection, onChange, onRemove }) {
  const lineId = `line-${selection.key}`;
  const sideId = `side-${selection.key}`;
  const missingLine = selection.line === "";

  return (
    <li className="flex items-start gap-3 border-t border-line px-4 py-3 first:border-t-0">
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-content">{selection.subjectName}</p>
        <p id={sideId} className="mt-0.5 text-xs text-subtle">
          {selection.prop.replace(/_/g, " ")}
          {selection.projected != null ? (
            <span className="tnum"> · proj {selection.projected}</span>
          ) : null}
        </p>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <DirectionToggle
          value={selection.direction}
          labelledBy={sideId}
          onChange={(direction) => onChange(selection.key, { direction })}
        />
        <div>
          <label htmlFor={lineId} className="sr-only">
            Line for {selection.subjectName} {selection.prop}
          </label>
          <input
            id={lineId}
            type="number"
            step="0.5"
            inputMode="decimal"
            value={selection.line}
            placeholder="Line"
            aria-invalid={missingLine || undefined}
            onChange={(e) => onChange(selection.key, { line: e.target.value })}
            className={cn(
              "tnum h-8 w-20 rounded-md border bg-canvas px-2 text-sm text-content",
              "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              missingLine ? "border-negative/50" : "border-line"
            )}
          />
        </div>
        <button
          type="button"
          onClick={() => onRemove(selection.key)}
          aria-label={`Remove ${selection.subjectName} ${selection.prop}`}
          className="rounded-md p-1.5 text-subtle transition-colors hover:bg-elevated hover:text-negative"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </li>
  );
}

export default function BetSlip({
  selections,
  onChange,
  onRemove,
  onClear,
  onSubmit,
  submitting,
  isLoggedIn,
  error,
}) {
  const count = selections.length;
  if (count === 0) return null;

  const incomplete = selections.filter((s) => s.line === "" || Number.isNaN(Number(s.line)));
  const canSubmit = isLoggedIn && incomplete.length === 0 && !submitting;

  return (
    // Sticky rather than fixed so it sits inside the page's scroll container
    // and never covers the roster it was built from.
    <div className="sticky bottom-4 z-30 rounded-xl border border-line-strong bg-surface shadow-lg">
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <h2 className="text-sm font-semibold text-content">
          Bet slip
          <span className="ml-1.5 text-muted">({count})</span>
        </h2>
        <button
          type="button"
          onClick={onClear}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-subtle hover:bg-elevated hover:text-content"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          Clear
        </button>
      </div>

      {/* Capped height so a long slip can't push the submit button off screen. */}
      <ul className="max-h-64 overflow-y-auto border-t border-line">
        {selections.map((selection) => (
          <SlipRow
            key={selection.key}
            selection={selection}
            onChange={onChange}
            onRemove={onRemove}
          />
        ))}
      </ul>

      <div className="space-y-2 border-t border-line px-4 py-3">
        {error ? (
          <p role="alert" className="text-sm text-negative">
            {error}
          </p>
        ) : null}
        {!isLoggedIn ? (
          <p className="text-sm text-muted">Sign in to track these bets.</p>
        ) : incomplete.length ? (
          <p className="text-sm text-muted">
            {incomplete.length} {incomplete.length === 1 ? "selection needs" : "selections need"} a
            line.
          </p>
        ) : null}
        <Button className="w-full" size="lg" disabled={!canSubmit} loading={submitting} onClick={onSubmit}>
          Track {count} {count === 1 ? "bet" : "bets"}
        </Button>
      </div>
    </div>
  );
}
