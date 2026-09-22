// src/pages/MatchupPage.jsx
//
// Browse matchups, pick a player, see the full projection, add the prop, keep
// browsing. One screen.
//
// Two things changed after the first round of testing:
//
//   1. The roster showed everyone. That's five receivers who play special
//      teams and a third quarterback. It now defaults to the players who
//      actually take the field, ranked by snaps or minutes, with a toggle for
//      the rare deep-bench lookup.
//   2. Clicking a player gave a projected number and nothing else, so anyone
//      wanting the probability or the range had to leave for the Projections
//      tab and retype the player and opponent. The projection view now opens
//      over this screen instead, and closing it leaves the slip intact.

import React, { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { AlertCircle, ArrowLeft, Users } from "lucide-react";

import Card, { CardBody } from "../components/ui/Card.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import BetSlip from "../components/matchup/BetSlip.jsx";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import PlayerRow from "../components/matchup/PlayerRow.jsx";
import PlayerProjectionPanel from "../components/matchup/PlayerProjectionPanel.jsx";
import { useMatchupRoster } from "../hooks/useSchedule.js";
import { useTrackBets } from "../hooks/useBets.js";
import { useAuth } from "../contexts/AuthContext.jsx";
import { cn } from "../utils/cn.js";

function RosterColumn({ title, subtitle, players, showAll, selectionsByPlayer,
                       onOpenPlayer, onOpenTeam, teamSelectionCount }) {
  // `is_primary` is decided server-side because the rule differs by sport -
  // top N per position group in the NFL, top of the rotation by minutes in the
  // NBA. Both lists come down in one response, so the toggle is instant and
  // costs no refetch.
  const visible = showAll ? players : players.filter((p) => p.is_primary);
  const hidden = players.length - visible.length;

  return (
    <Card className="overflow-hidden">
      <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-content">{title}</h2>
          <p className="text-xs text-subtle">
            {subtitle}
            {hidden > 0 ? ` · ${hidden} more hidden` : ""}
          </p>
        </div>
        {/* Team markets live here rather than on a separate screen. The API
            has always returned team_props for the matchup; nothing rendered
            them, so projecting a team meant going to the Projections page and
            re-entering both teams by hand - the exact step this flow removes
            for players. */}
        {onOpenTeam ? (
          <button
            type="button"
            onClick={onOpenTeam}
            className={cn(
              "shrink-0 rounded-md border border-line px-2.5 py-1.5 text-2xs font-semibold",
              "uppercase tracking-wider text-subtle transition-colors",
              "hover:border-line-strong hover:bg-elevated hover:text-content",
              "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            )}
          >
            Team props
            {teamSelectionCount ? (
              <span className="ml-1 text-accent">({teamSelectionCount})</span>
            ) : null}
          </button>
        ) : null}
      </div>

      {visible.length ? (
        <ul className="max-h-[30rem] overflow-y-auto">
          {visible.map((player) => (
            <PlayerRow
              key={player.id}
              player={player}
              selectedCount={(selectionsByPlayer.get(String(player.id)) ?? new Set()).size}
              onOpen={onOpenPlayer}
            />
          ))}
        </ul>
      ) : (
        <CardBody>
          <p className="text-sm text-muted">
            {players.length
              ? "No players with recent appearances. Turn on “show all” to see the full roster."
              : "No roster found for this team. The player data may not cover this season yet."}
          </p>
        </CardBody>
      )}
    </Card>
  );
}

export default function MatchupPage() {
  const { league, gameId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const { isAuthenticated } = useAuth();
  const { data, isLoading, isError, error, refetch } = useMatchupRoster(league, gameId);
  const trackBets = useTrackBets();

  // The slip lives above the router now (contexts/BetSlipContext.jsx). It used
  // to be useState here, which meant navigating to another matchup unmounted
  // this component and silently threw the user's selections away.
  const slip = useBetSlip();
  const [showAll, setShowAll] = useState(false);
  // One overlay, two kinds of subject. `activeSubject` carries the mode with
  // it so the panel never has to guess from the shape of the object.
  const [activeSubject, setActiveSubject] = useState(null);
  const [submitError, setSubmitError] = useState(null);
  const [confirmation, setConfirmation] = useState(null);

  const matchup = data?.matchup;

  // Arriving from a bet-slip row in another matchup: ?player=<id> says which
  // projection to open. Deferred until the roster resolves, because the
  // overlay takes a player object rather than an id.
  //
  // The param is cleared once used (replace, not push) so the Back button
  // returns to where the user came from rather than reopening the overlay,
  // and a manual refresh doesn't pop it up again.
  useEffect(() => {
    const wanted = searchParams.get("player");
    const wantedTeam = searchParams.get("team"); // "home" | "away"
    if ((!wanted && !wantedTeam) || !data) return;
    if (wantedTeam === "home" || wantedTeam === "away") {
      const m = data.matchup;
      const isHome = wantedTeam === "home";
      setActiveSubject({
        mode: "team",
        subject: {
          id: isHome ? m.home_team_id : m.away_team_id,
          name: isHome ? m.home_team_name : m.away_team_name,
          team_id: isHome ? m.home_team_id : m.away_team_id,
          team_abbr: isHome ? m.home_team_abbr : m.away_team_abbr,
          is_home: isHome,
        },
      });
    } else {
      const player = [...data.home_players, ...data.away_players].find(
        (p) => String(p.id) === String(wanted)
      );
      if (player) setActiveSubject({ mode: "player", subject: player });
    }
    const next = new URLSearchParams(searchParams);
    next.delete("player");
    next.delete("team");
    next.delete("prop");
    setSearchParams(next, { replace: true });
  }, [data, searchParams, setSearchParams]);

  // Only this matchup's picks light up the roster - the slip may also hold
  // selections from games the user isn't looking at.
  const selectionsByPlayer = useMemo(() => {
    const map = new Map();
    for (const s of slip.list) {
      if (s.league !== league || String(s.gameId) !== String(gameId)) continue;
      // Team rows have their own counter on the column header; counting them
      // here would light up whichever player happens to share the id.
      if (s.kind === "team") continue;
      const key = String(s.subjectId);
      if (!map.has(key)) map.set(key, new Set());
      map.get(key).add(s.prop);
    }
    return map;
  }, [slip.list, league, gameId]);

  const teamSelectionCounts = useMemo(() => {
    const counts = new Map();
    for (const s of slip.list) {
      if (s.league !== league || String(s.gameId) !== String(gameId)) continue;
      if (s.kind !== "team") continue;
      counts.set(String(s.subjectId), (counts.get(String(s.subjectId)) || 0) + 1);
    }
    return counts;
  }, [slip.list, league, gameId]);

  // A team is a projection subject exactly like a player: it has an id, a
  // name, and a side of the fixture. Built here from the matchup rather than
  // fetched, because the schedule already carries everything needed.
  const teamSubject = (isHome) =>
    matchup
      ? {
          id: isHome ? matchup.home_team_id : matchup.away_team_id,
          name: isHome ? matchup.home_team_name : matchup.away_team_name,
          team_id: isHome ? matchup.home_team_id : matchup.away_team_id,
          team_abbr: isHome ? matchup.home_team_abbr : matchup.away_team_abbr,
          is_home: isHome,
        }
      : null;

  const handleAdd = ({ player, mode = "player", prop, projected, line, direction, opponentTeamId }) => {
    setSubmitError(null);
    slip.add({
      // Everything needed to submit, price and navigate back to this pick
      // WITHOUT the route it was created from - the slip outlives this page.
      league,
      gameId,
      gameDate: matchup?.game_date ?? null,
      matchupLabel: matchup
        ? `${matchup.away_team_name} at ${matchup.home_team_name}`
        : null,
      // `kind` decides which id field the bet payload uses on submit. Without
      // it a team prop would be posted as a player id and rejected.
      kind: mode,
      subjectId: player.id,
      subjectName: player.name,
      teamId: player.team_id,
      opponentTeamId,
      isHome: player.is_home,
      prop,
      projected,
      line,
      direction,
    });
  };

  const handleSubmit = async () => {
    setSubmitError(null);
    // Each selection carries its own league and game. Reading them from the
    // route (as this did) was only ever correct while the slip couldn't hold
    // anything from another matchup.
    const payload = slip.list.map((s) => ({
      sport: s.league === "nba" ? "BASKETBALL" : "FOOTBALL",
      prop_type: s.prop,
      line: Number(s.line),
      direction: s.direction,
      is_home: s.isHome,
      opponent_team_id: s.opponentTeamId,
      // A team bet carries a TEAM id, not a player id. The two are separate
      // columns on `bets` and the API rejects a payload naming neither.
      ...(s.league === "nba"
        ? {
            basketball_game_id: Number(s.gameId),
            ...(s.kind === "team"
              ? { basketball_team_id: Number(s.subjectId) }
              : { basketball_player_id: Number(s.subjectId) }),
          }
        : {
            nfl_game_id: Number(s.gameId),
            ...(s.kind === "team"
              ? { nfl_team_id: Number(s.subjectId) }
              : { nfl_player_id: String(s.subjectId) }),
          }),
    }));

    try {
      const created = await trackBets.mutateAsync(payload);
      slip.clear();
      setConfirmation(`Tracked ${created.length} ${created.length === 1 ? "bet" : "bets"}.`);
    } catch (err) {
      setSubmitError(err.message || "Could not track these bets.");
    }
  };

  if (isLoading) {
    return (
      <div className="space-y-3">
        <div className="skeleton h-20 rounded-xl" />
        <div className="grid gap-3 lg:grid-cols-2">
          <div className="skeleton h-96 rounded-xl" />
          <div className="skeleton h-96 rounded-xl" />
        </div>
      </div>
    );
  }

  if (isError || !matchup) {
    return (
      <Card>
        <EmptyState
          icon={AlertCircle}
          tone="negative"
          title="Couldn't load this matchup"
          description={error?.message}
          action={
            <Button variant="secondary" size="sm" onClick={() => refetch()}>
              Retry
            </Button>
          }
        />
      </Card>
    );
  }

  const selectionList = slip.list;
  const totalPlayers = data.home_players.length + data.away_players.length;
  const primaryPlayers = [...data.home_players, ...data.away_players].filter(
    (p) => p.is_primary
  ).length;

  return (
    <div className="space-y-4">
      <Link
        to="/"
        className="inline-flex items-center gap-1.5 rounded-md text-sm text-muted hover:text-content"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        All matchups
      </Link>

      <Card>
        <CardBody className="py-4">
          <p className="text-xs text-subtle">
            {matchup.game_date}
            {matchup.week ? ` · Week ${matchup.week}` : ""}
          </p>
          <h1 className="mt-1 text-base font-semibold text-content">
            {matchup.away_team_name} at {matchup.home_team_name}
          </h1>
          <p className="mt-1 text-xs text-subtle">
            Tap a player for their full projection, or “Team props” for team
            markets. Home and away come from the schedule.
          </p>
        </CardBody>
      </Card>

      {confirmation ? (
        <Card>
          <CardBody className="flex items-center justify-between gap-3 py-3">
            <p role="status" className="text-sm text-positive">
              {confirmation}
            </p>
            <Link to="/history" className="text-sm font-medium text-accent-text hover:underline">
              View history
            </Link>
          </CardBody>
        </Card>
      ) : null}

      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-subtle">
          Showing {showAll ? totalPlayers : primaryPlayers} of {totalPlayers} players
        </p>
        <button
          type="button"
          role="switch"
          aria-checked={showAll}
          onClick={() => setShowAll((v) => !v)}
          className={cn(
            "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
            showAll
              ? "border-accent bg-accent/12 text-accent-text"
              : "border-line bg-surface text-muted hover:border-line-strong hover:text-content"
          )}
        >
          {showAll ? "Showing full roster" : "Show all players"}
        </button>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <RosterColumn
          title={matchup.away_team_name || matchup.away_team_abbr}
          subtitle="Away"
          players={data.away_players}
          showAll={showAll}
          selectionsByPlayer={selectionsByPlayer}
          onOpenPlayer={(p) => setActiveSubject({ mode: "player", subject: p })}
          onOpenTeam={() =>
            setActiveSubject({ mode: "team", subject: teamSubject(false) })
          }
          teamSelectionCount={teamSelectionCounts.get(String(matchup.away_team_id))}
        />
        <RosterColumn
          title={matchup.home_team_name || matchup.home_team_abbr}
          subtitle="Home"
          players={data.home_players}
          showAll={showAll}
          selectionsByPlayer={selectionsByPlayer}
          onOpenPlayer={(p) => setActiveSubject({ mode: "player", subject: p })}
          onOpenTeam={() =>
            setActiveSubject({ mode: "team", subject: teamSubject(true) })
          }
          teamSelectionCount={teamSelectionCounts.get(String(matchup.home_team_id))}
        />
      </div>

      {!selectionList.length ? (
        <Card>
          <EmptyState
            icon={Users}
            title="Nothing selected yet"
            description="Tap a player to see their projection, probability and range, then add the markets you want. Picks from both teams are tracked together."
          />
        </Card>
      ) : null}

      <BetSlip
        selections={slip.list}
        onChange={slip.update}
        onRemove={slip.remove}
        onClear={slip.clear}
        onSubmit={handleSubmit}
        submitting={trackBets.isPending}
        isLoggedIn={isAuthenticated}
        error={submitError}
        // Picks from THIS matchup open the overlay in place; anything else
        // has to navigate first. Handled here because only the page knows
        // which matchup is on screen.
        currentLeague={league}
        currentGameId={gameId}
        onOpenSelection={(selection) => {
          // A team row reopens the TEAM overlay. Looking it up in the player
          // list by id would open whichever player happens to share the
          // number - or nothing.
          if (selection.kind === "team") {
            setActiveSubject({ mode: "team", subject: teamSubject(Boolean(selection.isHome)) });
            return;
          }
          const player =
            [...data.home_players, ...data.away_players].find(
              (p) => String(p.id) === String(selection.subjectId)
            ) ?? null;
          if (player) setActiveSubject({ mode: "player", subject: player });
        }}
      />

      {/* Rendered last so it layers over everything. Selections live in the
          slip context, so dismissing this leaves them exactly as they were. */}
      <PlayerProjectionPanel
        open={Boolean(activeSubject?.subject)}
        onClose={() => setActiveSubject(null)}
        subject={activeSubject?.subject ?? null}
        mode={activeSubject?.mode ?? "player"}
        matchup={matchup}
        league={league}
        gameId={gameId}
        // Team markets come from a different list on the same response - it
        // was already being returned and simply never rendered.
        propKeys={
          activeSubject?.mode === "team" ? data.team_props : data.player_props
        }
        selections={slip.selections}
        onAdd={handleAdd}
        onRemove={slip.remove}
      />
    </div>
  );
}
