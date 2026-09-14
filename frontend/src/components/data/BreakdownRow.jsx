// src/components/data/BreakdownRow.jsx
import React from "react";

// Replaces the "- Label: value" bulleted list, which read like debug output.
export default function BreakdownRow({ label, value }) {
  return (
    <div className="flex items-center justify-between border-t border-line py-2.5 text-sm first:border-t-0">
      <span className="text-muted">{label}</span>
      <span className="tnum font-semibold text-content">{value ?? "—"}</span>
    </div>
  );
}
