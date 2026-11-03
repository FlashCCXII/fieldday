// src/components/playbook/PlayerTeamPicker.jsx - Playbook's "Players & teams"
// filter. The card shows a summary (chips you can tap off) and a button;
// the button opens a centred dialog with a search box, Players / Teams tabs
// and two checkbox columns per row. Changes apply as you tick; Done (or
// Escape / clicking outside) closes it.
//
//   Players  Include = their best qualifying leg goes in the slip
//            Exclude = never in the slip
//   Teams    Only    = legs in that sport come only from these teams
//            Exclude = no legs from this team
// Keys match playbook/generator.py: "league:player_id" and "league:ABBR".
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Search, Users, X } from "lucide-react";

import Modal from "../ui/Modal.jsx";
import Button from "../ui/Button.jsx";
import SportIcon from "../brand/SportIcon.jsx";
import { cn } from "../../utils/cn.js";

const toggle = (list, v) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
const chipCls = "inline-flex shrink-0 items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold";

// Ticking one side clears the other: a player can't be both in and out.
function setSide(f, set, k, side, inKey, outKey) {
  if (side === "in") set({ [inKey]: toggle(f[inKey], k), [outKey]: f[outKey].filter((x) => x !== k) });
  else set({ [outKey]: toggle(f[outKey], k), [inKey]: f[inKey].filter((x) => x !== k) });
}

function useOptions(pool, sports, leagues) {
  return useMemo(() => {
    const name = (id) => leagues.find((l) => l.id === id)?.short_name ?? id.toUpperCase();
    const order = leagues.map((l) => l.id);
    const players = new Map();
    const teams = new Map();
    for (const p of pool) {
      if (sports.length && !sports.includes(p.league)) continue;
      players.set(`${p.league}:${p.player_id}`, { label: p.player_name, sub: `${p.team_abbr ?? ""} · ${name(p.league)}`, league: p.league });
      if (p.team_abbr) teams.set(`${p.league}:${p.team_abbr}`, { label: p.team_abbr, sub: name(p.league), league: p.league });
    }
    const sort = (m) => [...m.entries()].sort((a, b) =>
      order.indexOf(a[1].league) - order.indexOf(b[1].league) || a[1].label.localeCompare(b[1].label));
    return { players: sort(players), teams: sort(teams) };
  }, [pool, sports, leagues]);
}

/** Names for keys whatever the current sport filter, so chips always read. */
function useNames(pool) {
  return useMemo(() => {
    const m = {};
    for (const p of pool) {
      m[`${p.league}:${p.player_id}`] = p.player_name;
      if (p.team_abbr) m[`${p.league}:${p.team_abbr}`] = `${p.team_abbr} (${p.league.toUpperCase()})`;
    }
    return m;
  }, [pool]);
}

export default function PlayerTeamPicker({ f, set, pool, leagues }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState("players");
  const [q, setQ] = useState("");
  const input = useRef(null);
  const opts = useOptions(pool, f.sports, leagues);
  const names = useNames(pool);
  const label = (k) => names[k] ?? k.split(":")[1];

  useEffect(() => {
    if (!open) return undefined;
    const t = setTimeout(() => input.current?.focus(), 0);
    return () => clearTimeout(t);
  }, [open, tab]);

  const isPlayers = tab === "players";
  const [inKey, outKey] = isPlayers ? ["must_players", "never_players"] : ["include_teams", "exclude_teams"];
  const rows = (isPlayers ? opts.players : opts.teams)
    .filter(([, o]) => !q.trim() || o.label.toLowerCase().includes(q.trim().toLowerCase()));
  const count = f.must_players.length + f.never_players.length + f.include_teams.length + f.exclude_teams.length;
  const clearAll = () => set({ must_players: [], never_players: [], include_teams: [], exclude_teams: [] });

  const chips = [
    ...f.must_players.map((k) => ["must_players", k, `Include: ${label(k)}`, true]),
    ...f.include_teams.map((k) => ["include_teams", k, `Only: ${label(k)}`, true]),
    ...f.never_players.map((k) => ["never_players", k, label(k), false]),
    ...f.exclude_teams.map((k) => ["exclude_teams", k, label(k), false]),
  ];

  return (
    <div className="space-y-2 border-t border-line pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
          <Users className="h-3.5 w-3.5" aria-hidden="true" /> Players &amp; teams{count ? ` (${count})` : ""}
        </Button>
        {!count ? <span className="text-xs text-subtle">Include or keep out specific players and teams.</span> : null}
        {chips.map(([key, k, text, inc]) => (
          <button key={`${key}:${k}`} type="button" onClick={() => set({ [key]: f[key].filter((x) => x !== k) })}
                  aria-label={`Remove ${text}`}
                  className={cn(chipCls, inc ? "border-accent bg-accent/10 text-accent-text" : "border-line text-muted line-through decoration-1")}>
            {text} <X className="h-3 w-3" aria-hidden="true" />
          </button>
        ))}
      </div>

      <Modal open={open} onClose={() => setOpen(false)} title="Players & teams"
             description="Tick to include or keep out. Changes apply as you go." bodyClassName="p-0">
        <div className="space-y-3 border-b border-line p-4">
          <div role="tablist" aria-label="Players or teams" className="flex gap-0.5 rounded-lg border border-line bg-surface p-0.5">
            {[["players", `Players (${opts.players.length})`], ["teams", `Teams (${opts.teams.length})`]].map(([v, l]) => (
              <button key={v} type="button" role="tab" aria-selected={tab === v} onClick={() => { setTab(v); setQ(""); }}
                      className={cn("flex-1 rounded-md px-3 py-1.5 text-sm font-medium",
                                    tab === v ? "bg-accent text-accent-fg" : "text-muted hover:text-content")}>{l}</button>
            ))}
          </div>
          <label className="flex items-center gap-2 rounded-md border border-line bg-canvas px-2">
            <Search className="h-4 w-4 text-subtle" aria-hidden="true" />
            <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} aria-label={`Search ${tab}`}
                   placeholder={isPlayers ? "Search a player" : "Search a team (e.g. DAL)"}
                   className="w-full bg-transparent py-2 text-sm text-content outline-none" />
          </label>
        </div>

        <div className="max-h-[55vh] overflow-y-auto">
          <div className="sticky top-0 z-10 grid grid-cols-[1fr_4.5rem_4.5rem] items-center gap-2 border-b border-line bg-surface px-4 py-2 text-2xs font-semibold uppercase tracking-wide text-subtle">
            <span>{isPlayers ? "Player" : "Team"}</span>
            <span className="text-center">{isPlayers ? "Include" : "Only"}</span>
            <span className="text-center">Exclude</span>
          </div>
          {rows.length ? (
            <ul>
              {rows.map(([k, o]) => {
                const inc = f[inKey].includes(k);
                const out = f[outKey].includes(k);
                return (
                  <li key={k} className="grid grid-cols-[1fr_4.5rem_4.5rem] items-center gap-2 border-b border-line px-4 py-2 last:border-b-0">
                    <span className="flex min-w-0 items-center gap-2">
                      <SportIcon league={o.league} size={14} title="" className="shrink-0 text-subtle" />
                      <span className="min-w-0">
                        <span className={cn("block truncate text-sm text-content", out && "line-through opacity-60")}>{o.label}</span>
                        <span className="block truncate text-xs text-subtle">{o.sub}</span>
                      </span>
                    </span>
                    <span className="flex justify-center">
                      <input type="checkbox" checked={inc} onChange={() => setSide(f, set, k, "in", inKey, outKey)}
                             aria-label={`${isPlayers ? "Include" : "Only"} ${o.label}`} className="h-4 w-4 accent-accent" />
                    </span>
                    <span className="flex justify-center">
                      <input type="checkbox" checked={out} onChange={() => setSide(f, set, k, "out", inKey, outKey)}
                             aria-label={`Exclude ${o.label}`} className="h-4 w-4 accent-accent" />
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="px-4 py-6 text-center text-sm text-subtle">
              {q.trim() ? `Nothing matching "${q.trim()}" has a pick right now.` : "No picks in the selected sports right now."}
            </p>
          )}
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-line p-4">
          <p className="text-xs text-subtle">
            {isPlayers ? "Include puts their best qualifying pick in the slip." : "Only keeps that sport's picks to the teams you tick."}
          </p>
          <div className="flex shrink-0 gap-2">
            {count ? <Button size="sm" variant="ghost" onClick={clearAll}>Clear all</Button> : null}
            <Button size="sm" onClick={() => setOpen(false)}>Done</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
