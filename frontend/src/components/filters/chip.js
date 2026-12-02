// src/components/filters/chip.js - the one filter look (item 26d, DESIGN.md
// "Section tabs"): text tabs, no pills. The selected one is Ink bold with a
// 3px Rule Blue underline. 44px tall, so each is a full tap target.
import { cn } from "../../utils/cn.js";

export const chipClass = (on) => cn(
  "inline-flex min-h-11 shrink-0 snap-start items-center gap-1.5 whitespace-nowrap border-b-[3px] px-1.5 text-sm transition-colors",
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
  on ? "border-accent font-bold text-content" : "border-transparent font-medium text-subtle hover:text-content",
);
