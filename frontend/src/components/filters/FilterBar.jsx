// src/components/filters/FilterBar.jsx - the shared filter bar (item 26d).
//
// One set of pieces for every filtered screen (Playbook, Hot & Cold, Top
// Picks, Players, Teams), so the same choice looks and works the same way:
//
//   SportChips     one scrollable row, "All" first (item 23i). Single or multi.
//   StatChips      the common stats as chips, "More" opens a window for the rest.
//   Segmented      a small either/or control (Hot / Cold / Both, Last 5 / 10).
//   FilterSheet    a "More filters (2)" button that opens a window (rule 26e:
//                  no long inline lists; the count shows what's set).
//
// State lives with the screen (usually useUrlFilters), not in here.
import React, { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, SlidersHorizontal } from "lucide-react";

import Modal from "../ui/Modal.jsx";
import Button from "../ui/Button.jsx";
import SportIcon from "../brand/SportIcon.jsx";
import { marketLabel } from "../../design/icons.js";
import { cn } from "../../utils/cn.js";
import { chipClass } from "./chip.js";

/** A horizontally scrolling row with edge fades and arrow buttons on wide screens. */
export function ScrollRow({ label, children, className }) {
  const ref = useRef(null);
  const [edges, setEdges] = useState({ left: false, right: false });
  const measure = () => {
    const el = ref.current;
    if (el) setEdges({ left: el.scrollLeft > 4, right: el.scrollLeft + el.clientWidth < el.scrollWidth - 4 });
  };
  useEffect(() => {
    measure();
    ref.current?.querySelector('[aria-checked="true"],[aria-pressed="true"]')?.scrollIntoView?.({ block: "nearest", inline: "center" });
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);
  const scroll = (dir) => ref.current?.scrollBy({ left: dir * ref.current.clientWidth * 0.8, behavior: "smooth" });
  const arrow = "absolute top-1/2 hidden -translate-y-1/2 rounded-full border border-line bg-surface p-1 text-muted shadow-sm hover:text-content sm:block";
  return (
    <div className={cn("relative", className)}>
      <div ref={ref} onScroll={measure} role="group" aria-label={label}
           className="-mx-1 flex snap-x gap-1.5 overflow-x-auto scroll-smooth px-1 py-0.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {children}
      </div>
      {edges.left ? (
        <>
          <div className="pointer-events-none absolute inset-y-0 left-0 w-8 bg-gradient-to-r from-canvas to-transparent" aria-hidden="true" />
          <button type="button" onClick={() => scroll(-1)} aria-label={`Scroll ${label} left`} className={cn(arrow, "left-0")}>
            <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </>
      ) : null}
      {edges.right ? (
        <>
          <div className="pointer-events-none absolute inset-y-0 right-0 w-8 bg-gradient-to-l from-canvas to-transparent" aria-hidden="true" />
          <button type="button" onClick={() => scroll(1)} aria-label={`Scroll ${label} right`} className={cn(arrow, "right-0")}>
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </>
      ) : null}
    </div>
  );
}

/**
 * Sport chips. Single: value is "all" or a league id. Multi: value is an
 * array, [] meaning all. `empty(id)` greys out a sport with nothing to show
 * right now (it stays visible, so the choice doesn't seem to vanish).
 */
export function SportChips({ leagues, value, onChange, multi = false, allowAll = true, empty }) {
  const isOn = (id) => (multi ? value.includes(id) : value === id);
  const allOn = multi ? !value.length : value === "all";
  const pick = (id) => {
    if (!multi) return onChange(id);
    if (id === "all") return onChange([]);
    return onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id]);
  };
  const role = multi ? {} : { role: "radio" };
  return (
    <ScrollRow label="Sports">
      {allowAll ? (
        <button type="button" {...role} {...(multi ? { "aria-pressed": allOn } : { "aria-checked": allOn })}
                onClick={() => pick("all")} className={chipClass(allOn)}>All</button>
      ) : null}
      {leagues.map((l) => {
        const off = empty?.(l.id) && !isOn(l.id);
        return (
          <button key={l.id} type="button" {...role} {...(multi ? { "aria-pressed": isOn(l.id) } : { "aria-checked": isOn(l.id) })}
                  onClick={() => pick(l.id)} disabled={off} title={off ? `Nothing for ${l.short_name} right now` : undefined}
                  className={cn(chipClass(isOn(l.id)), "disabled:cursor-not-allowed disabled:opacity-40")}>
            <SportIcon sport={l.sport} league={l.id} size={13} title="" /> {l.short_name}
          </button>
        );
      })}
    </ScrollRow>
  );
}

/**
 * The common stats as chips (most frequent first), the rest behind "More".
 * `stats` is a list of prop keys; value "" = all stats.
 */
export function StatChips({ stats, value, onChange, top = 5, label = (k) => marketLabel(k) }) {
  const [open, setOpen] = useState(false);
  const shown = stats.slice(0, top);
  const rest = stats.slice(top);
  const hidden = value && !shown.includes(value);
  if (!stats.length) return null;
  return (
    <>
      <ScrollRow label="Stats">
        <button type="button" aria-pressed={!value} onClick={() => onChange("")} className={chipClass(!value)}>All stats</button>
        {shown.map((k) => (
          <button key={k} type="button" aria-pressed={value === k} onClick={() => onChange(value === k ? "" : k)}
                  className={chipClass(value === k)}>{label(k)}</button>
        ))}
        {hidden ? <button type="button" aria-pressed onClick={() => onChange("")} className={chipClass(true)}>{label(value)}</button> : null}
        {rest.length ? (
          <button type="button" onClick={() => setOpen(true)} className={chipClass(false)}>More ({rest.length})</button>
        ) : null}
      </ScrollRow>
      <Modal open={open} onClose={() => setOpen(false)} title="Stats">
        <div className="flex flex-wrap gap-1.5">
          {stats.map((k) => (
            <button key={k} type="button" aria-pressed={value === k} onClick={() => { onChange(k); setOpen(false); }}
                    className={chipClass(value === k)}>{label(k)}</button>
          ))}
        </div>
      </Modal>
    </>
  );
}

/** Either/or control: options = [[value, label], ...]. */
export function Segmented({ label, options, value, onChange, className }) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("inline-flex gap-0.5 rounded-lg border border-line bg-surface p-0.5", className)}>
      {options.map(([v, l]) => (
        <button key={v} type="button" role="radio" aria-checked={value === v} onClick={() => onChange(v)}
                className={cn("rounded-md px-3 py-1 text-xs font-semibold transition-colors",
                              value === v ? "bg-accent text-accent-fg" : "text-muted hover:text-content")}>{l}</button>
      ))}
    </div>
  );
}

/** "More filters (n)" -> a window with the rest, plus Reset and Done. */
export function FilterSheet({ title = "More filters", count = 0, onReset, children, buttonLabel }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
        {buttonLabel ?? title}{count ? ` (${count})` : ""}
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title={title} bodyClassName="p-0">
        <div className="max-h-[60vh] space-y-4 overflow-y-auto p-4">{children}</div>
        <div className="flex items-center justify-between gap-3 border-t border-line p-4">
          {onReset ? <Button size="sm" variant="ghost" onClick={onReset}>Reset</Button> : <span />}
          <Button size="sm" onClick={() => setOpen(false)}>Done</Button>
        </div>
      </Modal>
    </>
  );
}

/** A labelled block inside a FilterSheet. */
export function FilterField({ label, children }) {
  return (
    <div className="space-y-1.5">
      <p className="text-xs font-semibold text-content">{label}</p>
      {children}
    </div>
  );
}
