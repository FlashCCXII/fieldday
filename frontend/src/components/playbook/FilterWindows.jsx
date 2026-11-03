// src/components/playbook/FilterWindows.jsx - Playbook's Games, Stats and
// More filters (item 24g, "no giant lists" rule 26e). Each is a button whose
// label shows the current choice; it opens a window with select all / clear.
// Games and stats are grouped per sport: DAL @ CHI can be on the same night in
// three sports, and NHL assists aren't NBA assists.
//
// Both use the generator's exclude lists ("league:game_id", "league:PROP"):
// everything is in until you untick it, so a new game or stat is never
// silently left out.
import React, { useState } from "react";
import { CalendarDays, ChartColumn, SlidersHorizontal } from "lucide-react";

import Modal from "../ui/Modal.jsx";
import Button from "../ui/Button.jsx";
import SportIcon from "../brand/SportIcon.jsx";
import { marketLabel } from "../../design/icons.js";
import { COPY } from "../../copy/index.js";
import { cn } from "../../utils/cn.js";
import { MORE_DEFAULTS, MORE_KEYS } from "./filterState.js";

const shortDay = (d) => (d ? new Date(`${d}T12:00:00`).toLocaleDateString(undefined, { weekday: "short", month: "numeric", day: "numeric" }) : "");
const chip = (on) => cn("inline-flex shrink-0 items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold",
  on ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted hover:text-content");
const sel = "rounded-md border border-line bg-canvas px-2 py-1.5 text-sm text-content";

function SportHeader({ id, name, onAll, onNone }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-subtle">
        <SportIcon league={id} size={12} title="" /> {name}
      </p>
      <span className="flex gap-3 text-xs font-semibold">
        <button type="button" onClick={onAll} className="text-accent-text hover:underline">Select all</button>
        <button type="button" onClick={onNone} className="text-muted hover:text-content hover:underline">Clear</button>
      </span>
    </div>
  );
}

function Footer({ onAll, onNone, onDone }) {
  return (
    <div className="flex items-center justify-between gap-3 border-t border-line p-4">
      <span className="flex gap-2">
        <Button size="sm" variant="ghost" onClick={onAll}>Select all</Button>
        <Button size="sm" variant="ghost" onClick={onNone}>Clear</Button>
      </span>
      <Button size="sm" onClick={onDone}>Done</Button>
    </div>
  );
}

export function GamesButton({ f, set, groups }) {
  const [open, setOpen] = useState(false);
  const all = groups.flatMap((g) => g.games.map(([k]) => k));
  const off = new Set(f.exclude_games);
  const selected = all.filter((k) => !off.has(k)).length;
  const setOff = (keys, on) => set({ exclude_games: on ? f.exclude_games.filter((k) => !keys.includes(k)) : [...new Set([...f.exclude_games, ...keys])] });
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)} disabled={!all.length}>
        <CalendarDays className="h-3.5 w-3.5" aria-hidden="true" /> {COPY.playbook.games(selected, all.length)}
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Games" description="Untick a game to leave it out." bodyClassName="p-0">
        <div className="max-h-[60vh] space-y-4 overflow-y-auto p-4">
          {groups.map((g) => (
            <section key={g.id} className="space-y-2">
              <SportHeader id={g.id} name={g.name} onAll={() => setOff(g.games.map(([k]) => k), true)}
                           onNone={() => setOff(g.games.map(([k]) => k), false)} />
              <div className="grid gap-2 sm:grid-cols-2">
                {g.games.map(([k, { label, day }]) => {
                  const on = !off.has(k);
                  return (
                    <label key={k} className={cn("flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2",
                                                 on ? "border-accent/60 bg-accent/5" : "border-line opacity-60")}>
                      <input type="checkbox" checked={on} onChange={() => setOff([k], !on)} className="h-4 w-4 accent-accent"
                             aria-label={`${label} ${shortDay(day)}`} />
                      <span className="min-w-0">
                        <span className="block truncate text-sm font-semibold text-content">{label}</span>
                        <span className="block text-xs text-subtle">{shortDay(day)}</span>
                      </span>
                    </label>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
        <Footer onAll={() => set({ exclude_games: [] })} onNone={() => set({ exclude_games: all })} onDone={() => setOpen(false)} />
      </Modal>
    </>
  );
}

export function StatsButton({ f, set, groups }) {
  const [open, setOpen] = useState(false);
  const all = groups.flatMap((g) => g.stats);
  const off = new Set(f.exclude_markets);
  const nOff = all.filter((k) => off.has(k)).length;
  const setOff = (keys, on) => set({ exclude_markets: on ? f.exclude_markets.filter((k) => !keys.includes(k)) : [...new Set([...f.exclude_markets, ...keys])] });
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)} disabled={!all.length}>
        <ChartColumn className="h-3.5 w-3.5" aria-hidden="true" /> {COPY.playbook.stats(nOff)}
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Stats" description="Tap a stat to leave it out." bodyClassName="p-0">
        <div className="max-h-[60vh] space-y-4 overflow-y-auto p-4">
          {groups.map((g) => (
            <section key={g.id} className="space-y-2">
              <SportHeader id={g.id} name={g.name} onAll={() => setOff(g.stats, true)} onNone={() => setOff(g.stats, false)} />
              <div className="flex flex-wrap gap-1.5">
                {g.stats.map((k) => {
                  const on = !off.has(k);
                  return (
                    <button key={k} type="button" aria-pressed={on} onClick={() => setOff([k], !on)}
                            className={cn(chip(on), !on && "line-through opacity-60")}>{marketLabel(k.split(":")[1])}</button>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
        <Footer onAll={() => set({ exclude_markets: [], include_markets: [] })} onNone={() => set({ exclude_markets: all, include_markets: [] })}
                onDone={() => setOpen(false)} />
      </Modal>
    </>
  );
}


export function MoreButton({ f, set }) {
  const [open, setOpen] = useState(false);
  const n = MORE_KEYS.filter((k) => f[k] !== MORE_DEFAULTS[k]).length;
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" /> {COPY.playbook.more(n)}
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="More filters" bodyClassName="p-0">
        <div className="grid gap-4 p-4 sm:grid-cols-2">
          <Field label="When">
            <select aria-label="When" value={f.window} onChange={(e) => set({ window: e.target.value })} className={sel}>
              <option value="today">Today</option><option value="tomorrow">Today and tomorrow</option><option value="week">This week</option>
            </select>
          </Field>
          <Field label="Over or under">
            <div className="flex gap-1">{[["", "Both"], ["OVER", "Overs"], ["UNDER", "Unders"]].map(([v, l]) => (
              <button key={v || "b"} type="button" aria-pressed={f.side === v} onClick={() => set({ side: v })} className={chip(f.side === v)}>{l}</button>))}
            </div>
          </Field>
          <Field label="Picks per game">
            <select aria-label="Picks per game" value={f.max_per_game} onChange={(e) => set({ max_per_game: Number(e.target.value) })} className={sel}>
              {[1, 2, 3].map((v) => <option key={v} value={v}>{v === 1 ? "One per game" : `Up to ${v}`}</option>)}
            </select>
          </Field>
          <Field label="Players with at least">
            <select aria-label="Minimum games played" value={f.min_games} onChange={(e) => set({ min_games: Number(e.target.value) })} className={sel}>
              {[[5, "5 games"], [10, "10 games"], [20, "20 games"], [41, "41 games"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </Field>
          <label className="flex items-center gap-2 text-sm text-content"><input type="checkbox" checked={f.one_per_team}
            onChange={(e) => set({ one_per_team: e.target.checked })} className="h-4 w-4 accent-accent" /> One pick per team</label>
          <label className="flex items-center gap-2 text-sm text-content"><input type="checkbox" checked={f.posted_only}
            onChange={(e) => set({ posted_only: e.target.checked })} className="h-4 w-4 accent-accent" /> Only lines an app has posted</label>
        </div>
        <div className="flex items-center justify-between gap-3 border-t border-line p-4">
          <Button size="sm" variant="ghost" onClick={() => set(MORE_DEFAULTS)}>Reset</Button>
          <Button size="sm" onClick={() => setOpen(false)}>Done</Button>
        </div>
      </Modal>
    </>
  );
}

function Field({ label, children }) {
  return (
    <div className="space-y-1.5">
      <p className="text-xs font-semibold text-content">{label}</p>
      {children}
    </div>
  );
}
