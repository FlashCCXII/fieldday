// src/hooks/useSubmitSlip.js
//
// Turn the slip into tracked bets. Moved out of MatchupPage when the slip
// became global (docs/AUDIT-2026-09.md, G3): the payload builder lived in the
// page, so a slip was only submittable from a matchup screen, even though it
// could hold picks from anywhere.

import { useState } from "react";
import { useBetSlip } from "../contexts/BetSlipContext.jsx";
import { useTrackBets } from "./useBets.js";
import { toApiLine } from "../utils/spread.js";
import { preferredBook } from "../utils/books.js";

/** One slip selection -> one /bets payload. Exported for tests and reuse. */
// The bets table's legacy `sport` enum, from a league's sport.
const SPORT_ENUM = { football: "FOOTBALL", basketball: "BASKETBALL" };

export function toBetPayload(s) {
  const isNba = s.league === "nba";
  const isTeam = s.kind === "team";
  if (s.league !== "nba" && s.league !== "nfl") {
    // League-generic leagues (CFB): league + generic refs only. The server
    // links, prices and settles from these (backend/gamelines/bets.py).
    return {
      sport: SPORT_ENUM[s.sport] ?? "FOOTBALL",
      league: s.league,
      prop_type: s.prop,
      line: Number(toApiLine(s.prop, s.line)),
      direction: s.direction,
      is_home: s.isHome,
      opponent_team_id: s.opponentTeamId,
      subject_kind: s.kind,
      subject_ref: String(s.subjectId),
      ...(s.gameId != null ? { game_ref: String(s.gameId) } : {}),
    };
  }
  return {
    sport: isNba ? "BASKETBALL" : "FOOTBALL",
    prop_type: s.prop,
    // Spreads sit in the slip book style; the API wants a margin.
    line: Number(toApiLine(s.prop, s.line)),
    direction: s.direction,
    is_home: s.isHome,
    opponent_team_id: s.opponentTeamId,
    // A team bet carries a TEAM id, not a player id: they're separate columns
    // on `bets`, and the API rejects a payload naming neither.
    ...(isNba
      ? {
          basketball_game_id: Number(s.gameId),
          ...(isTeam ? { basketball_team_id: Number(s.subjectId) } : { basketball_player_id: Number(s.subjectId) }),
        }
      : {
          nfl_game_id: Number(s.gameId),
          ...(isTeam ? { nfl_team_id: Number(s.subjectId) } : { nfl_player_id: String(s.subjectId) }),
        }),
  };
}

export function useSubmitSlip({ book = "" } = {}) {
  const slip = useBetSlip();
  const track = useTrackBets();
  const [error, setError] = useState(null);
  const [confirmation, setConfirmation] = useState(null);

  const incomplete = slip.list.filter((s) => s.line === "" || Number.isNaN(Number(s.line)));

  const submit = async () => {
    setError(null);
    setConfirmation(null);
    try {
      const created = await track.mutateAsync(
        slip.list.map((s) => ({ ...toBetPayload(s), ...(book ? { placed_book: book } : {}) })));
      slip.clear();
      setConfirmation(`Tracked ${created.length} ${created.length === 1 ? "bet" : "bets"}.`);
      return created;
    } catch (err) {
      setError(err.message || "Couldn't track these bets.");
      return null;
    }
  };

  return {
    submit,
    submitting: track.isPending,
    error,
    confirmation,
    dismissConfirmation: () => setConfirmation(null),
    incomplete,
  };
}

/**
 * Track one selection straight away, skipping the slip - the "Track now"
 * button. Uses the book last picked on the slip.
 */
export function useTrackNow() {
  const track = useTrackBets();
  const run = async (selection) => {
    const book = preferredBook();
    return track.mutateAsync([{ ...toBetPayload(selection), ...(book ? { placed_book: book } : {}) }]);
  };
  return { run, pending: track.isPending, error: track.error };
}
