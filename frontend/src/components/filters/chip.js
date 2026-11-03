// src/components/filters/chip.js - the one chip look for filters (item 26d).
import { cn } from "../../utils/cn.js";

export const chipClass = (on) => cn(
  "inline-flex shrink-0 snap-start items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition-colors",
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
  on ? "border-accent bg-accent/10 text-accent-text" : "border-line bg-surface text-muted hover:text-content",
);
