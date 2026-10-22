// src/components/home/SportRow.jsx - "Pick a sport" as one scrollable row (23i).
//
// Driven by the server's league registry, so a new sport is one config entry.
// Scroll-snap and native swipe on phones; arrow buttons and an edge fade on
// wider screens; every chip is keyboard-focusable. The last-used sport is
// marked and scrolled into view (it's where a tap would have taken you).
import React, { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import SportIcon from "../brand/SportIcon.jsx";
import { cn } from "../../utils/cn.js";

export default function SportRow({ leagues, current, onPick }) {
  const ref = useRef(null);
  const [edges, setEdges] = useState({ left: false, right: false });

  const measure = () => {
    const el = ref.current;
    if (!el) return;
    setEdges({ left: el.scrollLeft > 4, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 4 });
  };
  useEffect(() => {
    measure();
    const el = ref.current;
    el?.querySelector('[data-current="true"]')?.scrollIntoView?.({ block: "nearest", inline: "center" });
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [leagues.length, current]);

  const scroll = (dir) => ref.current?.scrollBy({ left: dir * ref.current.clientWidth * 0.8, behavior: "smooth" });

  return (
    <div className="relative">
      <div ref={ref} onScroll={measure} role="list" aria-label="Sports"
           className="-mx-1 flex snap-x snap-mandatory gap-2 overflow-x-auto scroll-smooth px-1 pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {leagues.map((l) => (
          <button key={l.id} type="button" role="listitem" onClick={() => onPick(l.id)}
                  data-current={l.id === current ? "true" : undefined}
                  aria-label={`${l.short_name}${l.id === current ? " (last used)" : ""}`}
                  className={cn("inline-flex shrink-0 snap-start items-center gap-2 rounded-full border bg-surface px-4 py-2 text-sm font-semibold text-content transition-colors",
                                "hover:border-accent hover:text-accent-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                                l.id === current ? "border-accent/60" : "border-line")}>
            <SportIcon sport={l.sport} league={l.id} size={18} title="" />
            {l.short_name}
          </button>
        ))}
      </div>
      {edges.left ? (
        <>
          <div className="pointer-events-none absolute inset-y-0 left-0 w-10 bg-gradient-to-r from-canvas to-transparent" aria-hidden="true" />
          <button type="button" onClick={() => scroll(-1)} aria-label="Scroll sports left"
                  className="absolute left-0 top-1/2 hidden -translate-y-1/2 rounded-full border border-line bg-surface p-1.5 text-muted shadow-sm hover:text-content sm:block">
            <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          </button>
        </>
      ) : null}
      {edges.right ? (
        <>
          <div className="pointer-events-none absolute inset-y-0 right-0 w-10 bg-gradient-to-l from-canvas to-transparent" aria-hidden="true" />
          <button type="button" onClick={() => scroll(1)} aria-label="Scroll sports right"
                  className="absolute right-0 top-1/2 hidden -translate-y-1/2 rounded-full border border-line bg-surface p-1.5 text-muted shadow-sm hover:text-content sm:block">
            <ChevronRight className="h-4 w-4" aria-hidden="true" />
          </button>
        </>
      ) : null}
    </div>
  );
}
