// src/pages/PlayersPage.jsx - the Players tab: a searchable directory across
// sports (item 19). Doubles as global search: type a name with "All".
// Filters: the shared bar (26d) with team / position / injury in a window,
// all in the URL; results a dozen at a time (26e).

import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Search, UserRound } from "lucide-react";

import Card from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import { FilterField, FilterSheet, SportChips } from "../components/filters/FilterBar.jsx";
import { useUrlFilters } from "../hooks/useUrlFilters.js";
import { useDebounced } from "../hooks/useDebounced.js";
import EmptyState from "../components/ui/EmptyState.jsx";
import PageHeader from "../components/layout/PageHeader.jsx";
import PlayerAvatar from "../components/data/PlayerAvatar.jsx";
import SportIcon from "../components/brand/SportIcon.jsx";
import { useLeagues } from "../hooks/useLeagues.js";
import { usePlayerSearch } from "../hooks/useHub.js";
import { cn } from "../utils/cn.js";

const INJURY = [["", "Any status"], ["healthy", "Healthy"], ["questionable", "Questionable"], ["doubtful", "Doubtful"], ["out", "Out"]];

export function InjuryTag({ status }) {
  if (!status) return null;
  const down = ["Out", "Doubtful", "Out last week"].includes(status);
  return (
    <span className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-2xs font-bold uppercase",
                        down ? "bg-negative/15 text-negative" : "bg-warning/15 text-warning")}>
      {status === "Out last week" ? "Out" : status}
    </span>
  );
}

const DEFAULTS = { sport: "all", q: "", team: "", pos: "", injury: "" };
const PAGE = 12;

export default function PlayersPage({ league: current }) {
  const { leagues } = useLeagues();
  const playerLeagues = leagues.filter((l) => (l.markets ?? ["player"]).includes("player"));
  // Shared filter bar (26d), state in the URL so Back returns to the same list.
  const defaults = useMemo(() => ({ ...DEFAULTS, sport: playerLeagues.some((l) => l.id === current) ? current : "all" }),
                           [current, playerLeagues.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const [f, set] = useUrlFilters(defaults);
  const league = f.sport === "all" ? "" : f.sport;
  const [q, setQ] = useState(f.q);
  const debounced = useDebounced(q, 300);
  useEffect(() => { if (debounced !== f.q) set({ q: debounced }); }, [debounced]); // eslint-disable-line react-hooks/exhaustive-deps
  const res = usePlayerSearch({ league: league || null, q: f.q, team: f.team, position: f.pos, injury: f.injury });
  const rows = res.data ?? [];
  const teams = [...new Set(rows.map((r) => r.team_abbr).filter(Boolean))].sort();
  const positions = [...new Set(rows.map((r) => r.position).filter(Boolean))].sort();
  const names = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  const [shown, setShown] = useState(PAGE);
  useEffect(() => { setShown(PAGE); }, [f.sport, f.q, f.team, f.pos, f.injury]);
  const extra = [f.team, f.pos, f.injury].filter(Boolean).length;
  const sel = "rounded-md border border-line bg-canvas px-2 py-1.5 text-sm text-content disabled:opacity-50";

  return (
    <div className="space-y-4">
      <PageHeader title="Players" subtitle="Search any player. Game log, injury status, matchup and projection." />
      <Card className="space-y-3 p-3">
        <SportChips leagues={playerLeagues} value={f.sport} onChange={(v) => set({ sport: v, team: "", pos: "", injury: "" })} />
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-line bg-canvas px-3 py-2">
            <Search className="h-4 w-4 text-subtle" aria-hidden="true" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search players"
                   aria-label="Search players" className="w-full bg-transparent text-sm text-content outline-none" />
          </label>
          <FilterSheet count={extra} onReset={() => set({ team: "", pos: "", injury: "" })}>
            <FilterField label="Team">
              <select aria-label="Team" value={f.team} onChange={(e) => set({ team: e.target.value })} disabled={!league} className={sel}>
                <option value="">{league ? "All teams" : "Pick a sport first"}</option>
                {teams.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </FilterField>
            <FilterField label="Position">
              <select aria-label="Position" value={f.pos} onChange={(e) => set({ pos: e.target.value })} disabled={!positions.length} className={sel}>
                <option value="">All positions</option>
                {positions.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
            </FilterField>
            {league === "nfl" ? (
              <FilterField label="Injury status">
                <select aria-label="Injury status" value={f.injury} onChange={(e) => set({ injury: e.target.value })} className={sel}>
                  {INJURY.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              </FilterField>
            ) : null}
          </FilterSheet>
        </div>
      </Card>

      {!league && f.q.trim().length < 2 ? (
        <Card><EmptyState icon={UserRound} title="Find a player" description="Pick a sport or type at least two letters." /></Card>
      ) : res.isLoading ? (
        <div className="skeleton h-72 rounded-card" />
      ) : !rows.length ? (
        <Card><EmptyState icon={UserRound} title="No players match" description="Try another name or filter." /></Card>
      ) : (
        <>
          <Card className="overflow-hidden">
            <ul className="divide-y divide-line">
              {rows.slice(0, shown).map((p) => (
                <li key={`${p.league}-${p.id}`}>
                  <Link to={`/players/${p.league}/${encodeURIComponent(p.id)}`}
                        className="flex items-center gap-3 px-4 py-2.5 hover:bg-elevated">
                    <PlayerAvatar name={p.name} headshotUrl={p.headshot_url} teamColor={p.team_color} size="md" />
                    <span className="min-w-0 flex-1">
                      <span className="type-title block truncate">{p.name}</span>
                      <span className="block truncate text-2xs text-subtle">{p.team_name || p.team_abbr}</span>
                    </span>
                    <InjuryTag status={p.injury_status} />
                    {p.position ? (
                      <span className="shrink-0 rounded-md bg-elevated px-1.5 py-0.5 font-display text-xs font-bold uppercase text-muted">
                        {p.position}
                      </span>
                    ) : null}
                    <SportIcon league={p.league} size={14} title={names[p.league]} className="shrink-0 text-subtle" />
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
          {rows.length > shown ? (
            <div className="flex justify-center">
              <Button variant="secondary" size="sm" onClick={() => setShown((n) => n + PAGE)}>Show more ({rows.length - shown} left)</Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
