// src/pages/PlayersPage.jsx - the Players tab: a searchable directory across
// sports (item 19). Doubles as global search: type a name with "All sports".

import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Search, UserRound } from "lucide-react";

import Card from "../components/ui/Card.jsx";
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

export default function PlayersPage({ league: current }) {
  const { leagues } = useLeagues();
  const playerLeagues = leagues.filter((l) => (l.markets ?? ["player"]).includes("player"));
  const [league, setLeague] = useState(playerLeagues.some((l) => l.id === current) ? current : "");
  const [q, setQ] = useState("");
  const [team, setTeam] = useState("");
  const [position, setPosition] = useState("");
  const [injury, setInjury] = useState("");
  const res = usePlayerSearch({ league: league || null, q, team, position, injury });
  const rows = res.data ?? [];
  const teams = [...new Set(rows.map((r) => r.team_abbr).filter(Boolean))].sort();
  const positions = [...new Set(rows.map((r) => r.position).filter(Boolean))].sort();
  const names = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));

  return (
    <div className="space-y-4">
      <PageHeader title="Players" subtitle="Search any player - game log, injury status, matchup and projection." />
      <Card className="space-y-3 p-3">
        <label className="flex items-center gap-2 rounded-lg border border-line bg-canvas px-3 py-2">
          <Search className="h-4 w-4 text-subtle" aria-hidden="true" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search players"
                 aria-label="Search players" className="w-full bg-transparent text-sm text-content outline-none" />
        </label>
        <div className="flex flex-wrap gap-2 text-xs">
          <select aria-label="Sport" value={league} onChange={(e) => { setLeague(e.target.value); setTeam(""); setPosition(""); }}
                  className="rounded-md border border-line bg-canvas px-2 py-1 text-content">
            <option value="">All sports</option>
            {playerLeagues.map((l) => <option key={l.id} value={l.id}>{l.short_name}</option>)}
          </select>
          <select aria-label="Team" value={team} onChange={(e) => setTeam(e.target.value)} disabled={!league}
                  className="rounded-md border border-line bg-canvas px-2 py-1 text-content disabled:opacity-50">
            <option value="">All teams</option>
            {teams.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
          <select aria-label="Position" value={position} onChange={(e) => setPosition(e.target.value)} disabled={!positions.length}
                  className="rounded-md border border-line bg-canvas px-2 py-1 text-content disabled:opacity-50">
            <option value="">All positions</option>
            {positions.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
          {league === "nfl" ? (
            <select aria-label="Injury status" value={injury} onChange={(e) => setInjury(e.target.value)}
                    className="rounded-md border border-line bg-canvas px-2 py-1 text-content">
              {INJURY.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          ) : null}
        </div>
      </Card>

      {!league && q.trim().length < 2 ? (
        <Card><EmptyState icon={UserRound} title="Find a player" description="Pick a sport or type at least two letters." /></Card>
      ) : res.isLoading ? (
        <div className="skeleton h-72 rounded-card" />
      ) : !rows.length ? (
        <Card><EmptyState icon={UserRound} title="No players match" description="Try another name or filter." /></Card>
      ) : (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-line">
            {rows.map((p) => (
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
      )}
    </div>
  );
}
