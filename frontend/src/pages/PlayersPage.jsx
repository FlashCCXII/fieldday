// src/pages/PlayersPage.jsx - Players (DESIGN.md, "Pages": "Tonight's Players").
//
// Search first: type a name to find anyone, in every sport or one, with team,
// position and injury filters in a window (26d), all in the URL so Back
// returns to the same list. With no search, the page leads with who's
// playing soonest, each player with their best play as a marked row (the same
// play row as Today's Sheet). Alphabetical rosters live on the team pages.

import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Search } from "lucide-react";

import Button from "../components/ui/Button.jsx";
import { FilterField, FilterSheet, SportChips } from "../components/filters/FilterBar.jsx";
import { useUrlFilters } from "../hooks/useUrlFilters.js";
import { useDebounced } from "../hooks/useDebounced.js";
import { useNow } from "../hooks/useNow.js";
import PageHeader from "../components/layout/PageHeader.jsx";
import SectionHead from "../components/sheet/SectionHead.jsx";
import PlayRow, { PlayHeads } from "../components/sheet/PlayRow.jsx";
import TeamBadge from "../components/data/TeamBadge.jsx";
import AvailabilityTag from "../components/data/AvailabilityTag.jsx";
import { useLeagues } from "../hooks/useLeagues.js";
import { useAllTopPicks, usePlayerSearch } from "../hooks/useHub.js";
import { dayKey } from "../utils/sheet.js";
import { formatDay } from "../utils/games.js";
import { COPY } from "../copy/index.js";

const P = COPY.playersPage;
const INJURY = [["", "Any status"], ["healthy", "Healthy"], ["questionable", "Questionable"], ["doubtful", "Doubtful"], ["out", "Out"]];

export function InjuryTag({ status }) {
  return <AvailabilityTag status={status} />;
}

const DEFAULTS = { sport: "all", q: "", team: "", pos: "", injury: "" };
const PAGE = 12;

/** Each player's best play on the soonest game day: one row per player, strongest first. */
function soonest(picks) {
  const days = [...new Set(picks.map((p) => p.game_date).filter(Boolean))].sort();
  const day = days[0] ?? null;
  const best = new Map();
  for (const p of picks) {
    if (day && p.game_date !== day) continue;
    const key = `${p.league}-${p.player_id}`;
    const cur = best.get(key);
    const better = !cur || Boolean(p.line_book) > Boolean(cur.line_book)
      || (Boolean(p.line_book) === Boolean(cur.line_book) && (p.probability ?? 0) > (cur.probability ?? 0));
    if (better) best.set(key, p);
  }
  const rows = [...best.values()].sort((a, b) => Number(Boolean(b.line_book)) - Number(Boolean(a.line_book))
    || (b.probability ?? 0) - (a.probability ?? 0));
  return { day, rows };
}

function Tonight({ league, now }) {
  const q = useAllTopPicks();
  const [shown, setShown] = useState(PAGE);
  useEffect(() => { setShown(PAGE); }, [league]);
  const { day, rows } = useMemo(
    () => soonest((q.data?.picks ?? []).filter((p) => !league || p.league === league)), [q.data, league]);
  const title = !day || day === dayKey(now) ? P.tonight : P.onDay(formatDay(day, true));
  return (
    <section aria-labelledby="tonight" className="min-w-0">
      <SectionHead id="tonight" title={title} note={rows.length ? P.bestNote : null} />
      {q.isLoading ? (
        <ul className="divide-y divide-line" aria-hidden="true">
          {Array.from({ length: 6 }).map((_, i) => <li key={i} className="py-2.5"><div className="skeleton h-10" /></li>)}
        </ul>
      ) : !rows.length ? (
        <p className="type-body py-3 text-sm">{P.none}</p>
      ) : (
        <>
          <PlayHeads />
          <ol className="divide-y divide-line border-b border-line">
            {rows.slice(0, shown).map((p, i) => (
              <PlayRow key={`${p.league}-${p.player_id}`} pick={p} rank={i + 1} marked index={i} now={now} />
            ))}
          </ol>
          {rows.length > shown ? (
            <div className="mt-4 flex justify-center">
              <Button variant="secondary" size="sm" onClick={() => setShown((n) => n + PAGE)}>{P.showMore(rows.length - shown)}</Button>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}

function Results({ res, names }) {
  const rows = res.data ?? [];
  const [shown, setShown] = useState(PAGE);
  useEffect(() => { setShown(PAGE); }, [res.data]);
  return (
    <section aria-labelledby="results" className="min-w-0">
      <SectionHead id="results" title={P.results} note={res.data ? String(rows.length) : null} />
      {res.isLoading ? (
        <ul className="divide-y divide-line" aria-hidden="true">
          {Array.from({ length: 6 }).map((_, i) => <li key={i} className="py-3"><div className="skeleton h-6" /></li>)}
        </ul>
      ) : !rows.length ? (
        <p className="type-body py-3 text-sm">{P.noMatch}</p>
      ) : (
        <>
          <ul className="divide-y divide-line border-b border-line">
            {rows.slice(0, shown).map((p) => (
              <li key={`${p.league}-${p.id}`}>
                <Link to={`/players/${p.league}/${encodeURIComponent(p.id)}`}
                      className="flex min-h-12 items-center gap-3 py-2 pr-1 hover:bg-elevated">
                  <span className="type-agate w-8 shrink-0">{p.position || ""}</span>
                  <span className="min-w-0 flex-1">
                    <span className="type-row block truncate">{p.name}</span>
                    <span className="mt-0.5 flex min-w-0 items-center gap-1.5">
                      <TeamBadge brand={p.team_color ? { abbr: p.team_abbr, color: p.team_color } : null} abbr={p.team_abbr} size="xs" />
                      <span className="type-table truncate">{[p.team_name, names[p.league]].filter(Boolean).join(", ")}</span>
                    </span>
                  </span>
                  <InjuryTag status={p.injury_status} />
                </Link>
              </li>
            ))}
          </ul>
          {rows.length > shown ? (
            <div className="mt-4 flex justify-center">
              <Button variant="secondary" size="sm" onClick={() => setShown((n) => n + PAGE)}>{P.showMore(rows.length - shown)}</Button>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}

export default function PlayersPage({ league: current }) {
  const now = useNow();
  const { leagues } = useLeagues();
  const playerLeagues = leagues.filter((l) => (l.markets ?? ["player"]).includes("player"));
  const defaults = useMemo(() => ({ ...DEFAULTS, sport: playerLeagues.some((l) => l.id === current) ? current : "all" }),
                           [current, playerLeagues.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const [f, set] = useUrlFilters(defaults);
  const league = f.sport === "all" ? "" : f.sport;
  const [q, setQ] = useState(f.q);
  const debounced = useDebounced(q, 300);
  useEffect(() => { if (debounced !== f.q) set({ q: debounced }); }, [debounced]); // eslint-disable-line react-hooks/exhaustive-deps
  const searching = f.q.trim().length >= 2;
  // Only a real search asks the directory; the empty page leads with tonight instead.
  const res = usePlayerSearch({ league: searching ? league || null : null, q: f.q, team: f.team, position: f.pos, injury: f.injury });
  const rows = res.data ?? [];
  const teams = [...new Set(rows.map((r) => r.team_abbr).filter(Boolean))].sort();
  const positions = [...new Set(rows.map((r) => r.position).filter(Boolean))].sort();
  const names = Object.fromEntries(leagues.map((l) => [l.id, l.short_name]));
  const extra = [f.team, f.pos, f.injury].filter(Boolean).length;
  const sel = "min-h-11 rounded border border-content bg-canvas px-2 text-base text-content disabled:opacity-50";

  return (
    <div className="max-w-3xl space-y-8">
      <div className="space-y-4">
        <PageHeader title={P.title} subtitle={P.subtitle} className="!mb-0" />
        <div className="flex items-center gap-2">
          <label className="flex min-h-12 min-w-0 flex-1 items-center gap-2 rounded border border-content bg-surface px-3">
            <Search className="h-5 w-5 shrink-0 text-muted" strokeWidth={1.75} aria-hidden="true" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={P.search} aria-label={P.search}
                   type="search" className="w-full bg-transparent text-base text-content outline-none placeholder:text-subtle" />
          </label>
          {searching ? (
            <FilterSheet count={extra} onReset={() => set({ team: "", pos: "", injury: "" })}>
              <FilterField label={P.team}>
                <select aria-label={P.team} value={f.team} onChange={(e) => set({ team: e.target.value })} disabled={!league} className={sel}>
                  <option value="">{league ? P.allTeams : P.pickSport}</option>
                  {teams.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </FilterField>
              <FilterField label={P.position}>
                <select aria-label={P.position} value={f.pos} onChange={(e) => set({ pos: e.target.value })} disabled={!positions.length} className={sel}>
                  <option value="">{P.allPositions}</option>
                  {positions.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </FilterField>
              {league === "nfl" ? (
                <FilterField label={P.injury}>
                  <select aria-label={P.injury} value={f.injury} onChange={(e) => set({ injury: e.target.value })} className={sel}>
                    {INJURY.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                </FilterField>
              ) : null}
            </FilterSheet>
          ) : null}
        </div>
        <div className="border-b border-line">
          <SportChips leagues={playerLeagues} value={f.sport} onChange={(v) => set({ sport: v, team: "", pos: "", injury: "" })} />
        </div>
        {q.trim().length === 1 ? <p className="type-agate">{P.typeMore}</p> : null}
      </div>

      {searching ? <Results res={res} names={names} /> : <Tonight league={league} now={now} />}
    </div>
  );
}
