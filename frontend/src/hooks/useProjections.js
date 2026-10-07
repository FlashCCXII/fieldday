// src/hooks/useProjections.js
//
// All projection fetching, centralized and routed through services/api.js
// (whose contract is unchanged - it just finally gets used). ProjectionPage
// previously hand-rolled fetch + URLSearchParams in three places, duplicating
// the base URL and bypassing api.js's error-detail extraction.

import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api.js";
import { describeLikelihood, ladderLookup } from "../utils/lines.js";
import { bookFromMargin, isSpread, toApiLine, isMoneyline } from "../utils/spread.js";
import { useLeagueMeta } from "./useLeagues.js";

const qs = (params) =>
  new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== "")
  ).toString();

function summaryEndpoint({ league, mode }) {
  if (league === "nba") return mode === "player" ? "/projections/summary" : "/team-projections/summary";
  return mode === "player" ? "/nfl/projections/summary/player" : "/nfl/projections/summary/team";
}

function detailEndpoint({ league, mode }) {
  if (league === "nba") return mode === "player" ? "/projections/player" : "/team-projections";
  return mode === "player" ? "/nfl/projections/player" : "/nfl/projections/team";
}

export function useRosters(league) {
  const teams = useQuery({
    queryKey: ["teams", league],
    queryFn: () => api.get(league === "nba" ? "/teams" : "/nfl/teams"),
    staleTime: 60 * 60 * 1000, // rosters barely change within a session
  });

  const players = useQuery({
    queryKey: ["players", league],
    queryFn: () => api.get(league === "nba" ? "/players" : "/nfl/players"),
    staleTime: 60 * 60 * 1000,
    select: (data) => {
      let list = data || [];
      if (league === "nfl") {
        const offensive = ["QB", "RB", "WR", "TE"];
        list = list.filter((p) => offensive.includes(p.position));
      }
      return [...list].sort((a, b) =>
        (a.full_name || a.display_name || "").localeCompare(b.full_name || b.display_name || "")
      );
    },
  });

  return { teams, players };
}

export function useProjectionSummary({ league, mode, subject, opponent, isHome, enabled, gameId }) {
  const subjectParam = mode === "player" ? { player_id: subject?.id } : { team_id: subject?.id };
  const { isGameLines } = useLeagueMeta(league);

  return useQuery({
    enabled: Boolean(enabled && subject && opponent && (!isGameLines || gameId != null)),
    queryKey: ["summary", league, mode, subject?.id, opponent?.id, isHome, isGameLines ? gameId : null],
    queryFn: async () => {
      if (isGameLines && mode === "player") {
        return api.get(`/leagues/${league}/players/${subject?.id}/summary?${qs({ game_id: gameId })}`);
      }
      if (isGameLines) {
        // One request gives both sides' tiles; pick this subject's side.
        const game = await api.get(`/leagues/${league}/games/${gameId}`);
        return isHome ? game.home : game.away;
      }
      return api.get(
        `${summaryEndpoint({ league, mode })}?${qs({
          ...subjectParam,
          opponent_team_id: opponent?.id,
          is_home: isHome,
        })}`
      );
    },
  });
}

export function useProjectionDetail({
  league,
  mode,
  subject,
  opponent,
  isHome,
  propType,
  line,
  direction,
  enabled = true,
  gameId,
}) {
  const subjectParam = mode === "player" ? { player_id: subject?.id } : { team_id: subject?.id };
  const numericLine = line !== "" && line !== null && !Number.isNaN(Number(line)) ? line : null;
  const { isGameLines } = useLeagueMeta(league);

  return useQuery({
    enabled: Boolean(enabled && propType && subject && opponent && (!isGameLines || gameId != null)),
    // Including line/direction in the key means TanStack Query caches each
    // variation and dedupes repeat requests as the user adjusts the line.
    queryKey: ["detail", league, mode, subject?.id, opponent?.id, isHome, propType, numericLine, direction,
               isGameLines ? gameId : null],
    queryFn: () =>
      isGameLines && mode === "player"
        ? api.post(
            `/leagues/${league}/players/${subject?.id}/price?${qs({
              game_id: gameId,
              market: propType,
              ...(numericLine != null ? { line: numericLine, direction } : {}),
            })}`,
            {}
          )
        : isGameLines
        ? api.post(
            `/leagues/${league}/games/${gameId}/price?${qs({
              team_id: subject?.id,
              market: propType,
              ...(numericLine != null ? { line: numericLine, direction } : {}),
            })}`,
            {}
          )
        : api.post(
            `${detailEndpoint({ league, mode })}?${qs({
              ...subjectParam,
              opponent_team_id: opponent?.id,
              prop_type: propType,
              is_home: isHome,
              ...(numericLine != null ? { line: numericLine, direction } : {}),
            })}`,
            // Params travel in the query string; the backend takes no JSON body here.
            {}
          ),
    placeholderData: (previous) => previous, // avoid flicker while re-fetching
  });
}

// --- Pricing a line: the fair line and the ladder ------------------------------
//
// The detail endpoint, asked WITHOUT a line, returns the projection plus
// `fair_line` (the half-point line closest to 50/50) and `ladder` (displayed
// over/under percentages at every half-point line), both computed server-side
// by the same function that prices a single line. So stepping the line is a
// lookup - no request per step, and no second copy of the probability maths
// in JavaScript. Only a line OFF the ladder (a whole number, or a team market,
// which has no ladder) falls back to asking the server for that exact line.

export function usePricedLine({
  league,
  mode,
  subject,
  opponent,
  isHome,
  propType,
  line,
  direction,
  enabled = true,
  gameId,
}) {
  // `line` arrives as the user sees it (book style for spreads); the API and
  // the ladder work in margin. utils/spread.js.
  const spread = isSpread(propType);
  const moneyline = isMoneyline(propType);
  const uiLine =
    line !== "" && line !== null && line !== undefined && !Number.isNaN(Number(line))
      ? Number(line)
      : null;
  const apiLine = uiLine == null ? null : Number(toApiLine(propType, uiLine));
  // Moneyline is priced without a line; never send one.
  const numericLine = moneyline ? null : apiLine;

  const base = useProjectionDetail({
    league, mode, subject, opponent, isHome, propType,
    line: null, direction: null, enabled, gameId,
  });
  // placeholderData keeps the PREVIOUS market's response on screen while the
  // new one loads; its ladder belongs to a different market, so never price
  // from it.
  const fresh = base.isSuccess && !base.isPlaceholderData;
  const ladder = fresh ? base.data?.ladder ?? null : null;
  const rung = ladderLookup(ladder, numericLine);
  const needsRequest = numericLine != null && !rung && (fresh || base.isError);

  const priced = useProjectionDetail({
    league, mode, subject, opponent, isHome, propType,
    line: numericLine, direction, enabled: enabled && needsRequest, gameId,
  });

  let pOver = null;
  let pUnder = null;
  if (rung) {
    pOver = rung.over;
    pUnder = rung.under;
  } else if (needsRequest && priced.data?.likelihood) {
    // The server priced the chosen side; the other is its complement.
    const p = priced.data.likelihood.percentage;
    pOver = direction === "UNDER" ? 100 - p : p;
    pUnder = direction === "UNDER" ? p : 100 - p;
  }
  // Moneyline has no line: the base response's likelihood IS the win chance.
  if (moneyline && fresh && base.data?.likelihood?.percentage != null) {
    pOver = base.data.likelihood.percentage;
    pUnder = 100 - pOver;
  }
  const pct = moneyline ? pOver : numericLine == null ? null : direction === "UNDER" ? pUnder : pOver;

  const rawFair = fresh ? base.data?.fair_line ?? null : null;
  const fairLine = spread ? bookFromMargin(rawFair) : rawFair;
  const conv = (v) => (spread ? bookFromMargin(v) : v ?? null);
  return {
    data: base.data,
    fresh,
    // Everything below is in the user's terms (book style for spreads).
    fairLine,
    // Only the step and the empty-field starting point are read from this by
    // the stepper, so the fair line is flipped to match the displayed line.
    ladder: ladder && spread ? { ...ladder, fair_line: fairLine } : ladder,
    numericLine: uiLine,
    marketLine: fresh ? conv(base.data?.market_line) : null,
    modelEstimate: fresh ? conv(base.data?.model_estimate) : null,
    // Lines books/DFS apps have posted (backend odds/), preferred book first.
    postedLines: fresh ? base.data?.market_lines ?? [] : [],
    pOver,
    pUnder,
    pct,
    pctText: describeLikelihood(pct),
    pending: (moneyline || uiLine != null) && pct == null && (base.isPending || priced.isFetching || priced.isPending),
    isLoading: base.isLoading,
    isError: base.isError || (needsRequest && priced.isError),
    error: base.error || priced.error,
    isFetching: base.isFetching || priced.isFetching,
    refetch: () => {
      base.refetch();
      if (needsRequest) priced.refetch();
    },
  };
}
