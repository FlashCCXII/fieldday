// src/components/matchup/MatchupSubjectPicker.jsx
//
// Pick a game, then pick who in it you want projected.
//
// Shared by the Projections page so it selects players the same way the
// Matchups tab does. The point isn't only fewer keystrokes: choosing from a
// real fixture means the opponent and home/away are *derived* rather than
// typed, so they can't be entered wrong — and the resulting projection is for
// a game that actually exists, which is what lets a bet tracked from it settle
// itself later.

import React, { useEffect, useMemo } from "react";
import { AlertCircle, CalendarDays } from "lucide-react";

import Combobox from "../ui/Combobox.jsx";
import Spinner from "../ui/Spinner.jsx";
import { useMatchupRoster, useSchedule } from "../../hooks/useSchedule.js";
import { cn } from "../../utils/cn.js";
import { formatStart, gameStatus } from "../../utils/games.js";

function matchupLabel(m) {
  const away = m.away_team_abbr || m.away_team_name || "TBC";
  const home = m.home_team_abbr || m.home_team_name || "TBC";
  // Playoff series already come wrapped: "(3-1)".
  const wrap = (r) => (r ? (r.startsWith("(") ? ` ${r}` : ` (${r})`) : "");
  const ar = wrap(m.away_record);
  const hr = wrap(m.home_record);
  return `${away}${ar} @ ${home}${hr}`;
}

function matchupHint(m) {
  const status = gameStatus(m);
  if (status === "final") return `${formatStart(m, true) || "Final"} · Final`;
  if (status === "live") return "Live now";
  if (status === "pending") return "Result pending";
  return formatStart(m, true);
}

export default function MatchupSubjectPicker({
  league,
  mode,
  matchup,
  onMatchupChange,
  subject,
  onSubjectChange,
}) {
  const schedule = useSchedule(league);
  const roster = useMatchupRoster(league, matchup?.game_id);

  const matchupOptions = useMemo(
    () =>
      (schedule.data ?? []).map((m) => ({
        ...m,
        // Combobox keys and labels off these; game_id alone isn't unique across
        // leagues, but this list is already scoped to one.
        id: m.game_id,
        name: matchupLabel(m),
        hint: matchupHint(m),
      })),
    [schedule.data]
  );

  const playerOptions = useMemo(() => {
    if (!roster.data) return [];
    return [...roster.data.away_players, ...roster.data.home_players].map((p) => ({
      ...p,
      hint: [p.team_abbr, p.position].filter(Boolean).join(" · "),
    }));
  }, [roster.data]);

  const teamOptions = useMemo(() => {
    const m = roster.data?.matchup;
    if (!m) return [];
    return [
      {
        id: m.away_team_id,
        name: m.away_team_name || m.away_team_abbr,
        team_abbr: m.away_team_abbr,
        is_home: false,
      },
      {
        id: m.home_team_id,
        name: m.home_team_name || m.home_team_abbr,
        team_abbr: m.home_team_abbr,
        is_home: true,
      },
    ];
  }, [roster.data]);

  // A subject from the previous matchup, or from the other mode, is no longer
  // valid — clear it rather than leaving a stale name in the field.
  useEffect(() => {
    onSubjectChange(null);
  }, [matchup?.game_id, mode]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-4">
      <Combobox
        label="Matchup"
        options={matchupOptions}
        value={matchup ? { ...matchup, id: matchup.game_id, name: matchupLabel(matchup) } : null}
        onSelect={onMatchupChange}
        disabled={schedule.isLoading}
        placeholder={schedule.isLoading ? "Loading schedule…" : "Search matchups…"}
      />

      {schedule.isError ? (
        <p role="alert" className="flex items-center gap-1.5 text-sm text-negative">
          <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
          {schedule.error?.message || "Couldn't load the schedule."}
        </p>
      ) : null}

      {!schedule.isLoading && !schedule.isError && matchupOptions.length === 0 ? (
        <p className="flex items-center gap-1.5 text-sm text-muted">
          <CalendarDays className="h-4 w-4 shrink-0" aria-hidden="true" />
          No fixtures found for this league. Switch to manual selection below.
        </p>
      ) : null}

      {matchup ? (
        roster.isLoading ? (
          <Spinner size="sm" label="Loading rosters" />
        ) : roster.isError ? (
          <p role="alert" className="text-sm text-negative">
            {roster.error?.message || "Couldn't load the rosters."}
          </p>
        ) : mode === "player" ? (
          <Combobox
            label="Player"
            options={playerOptions}
            value={subject}
            onSelect={onSubjectChange}
            placeholder="Search both rosters…"
          />
        ) : (
          <div>
            <span className="mb-1.5 block text-sm font-medium text-muted">Team</span>
            <div role="radiogroup" aria-label="Team" className="grid grid-cols-2 gap-2">
              {teamOptions.map((team) => (
                <button
                  key={`${team.id}-${team.is_home}`}
                  type="button"
                  role="radio"
                  aria-checked={subject?.id === team.id}
                  onClick={() => onSubjectChange(team)}
                  className={cn(
                    "rounded-lg border px-3 py-2.5 text-left transition-colors",
                    subject?.id === team.id
                      ? "border-accent bg-accent/12"
                      : "border-line bg-canvas hover:border-line-strong"
                  )}
                >
                  <span className="block truncate text-sm font-medium text-content">
                    {team.name}
                  </span>
                  <span className="text-2xs uppercase text-subtle">
                    {team.is_home ? "Home" : "Away"}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )
      ) : null}

      {matchup && subject ? (
        // Stated explicitly because these are no longer things the user set —
        // they should be able to see what was inferred on their behalf.
        <p className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-subtle">
          Projecting <span className="text-content">{subject.name}</span>{" "}
          {subject.is_home ? "at home vs" : "away at"}{" "}
          <span className="text-content">
            {subject.is_home ? matchup.away_team_name : matchup.home_team_name}
          </span>
          {matchup.game_date ? ` · ${matchup.game_date}` : ""}
        </p>
      ) : null}
    </div>
  );
}
