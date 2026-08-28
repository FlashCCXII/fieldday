// src/hooks/useProjections.js
//
// All projection fetching, centralized and routed through services/api.js
// (whose contract is unchanged - it just finally gets used). ProjectionPage
// previously hand-rolled fetch + URLSearchParams in three places, duplicating
// the base URL and bypassing api.js's error-detail extraction.

import { useQuery } from "@tanstack/react-query";
import { api } from "../services/api.js";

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

export function useProjectionSummary({ league, mode, subject, opponent, isHome, enabled }) {
  const subjectParam = mode === "player" ? { player_id: subject?.id } : { team_id: subject?.id };

  return useQuery({
    enabled: Boolean(enabled && subject && opponent),
    queryKey: ["summary", league, mode, subject?.id, opponent?.id, isHome],
    queryFn: () =>
      api.get(
        `${summaryEndpoint({ league, mode })}?${qs({
          ...subjectParam,
          opponent_team_id: opponent?.id,
          is_home: isHome,
        })}`
      ),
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
}) {
  const subjectParam = mode === "player" ? { player_id: subject?.id } : { team_id: subject?.id };
  const numericLine = line !== "" && line !== null && !Number.isNaN(Number(line)) ? line : null;

  return useQuery({
    enabled: Boolean(propType && subject && opponent),
    // Including line/direction in the key means TanStack Query caches each
    // variation and dedupes repeat requests as the user adjusts the line.
    queryKey: ["detail", league, mode, subject?.id, opponent?.id, isHome, propType, numericLine, direction],
    queryFn: () =>
      api.post(
        `${detailEndpoint({ league, mode })}?${qs({
          ...subjectParam,
          opponent_team_id: opponent?.id,
          prop_type: propType,
          is_home: isHome,
          ...(numericLine ? { line: numericLine, direction } : {}),
        })}`,
        // Params travel in the query string; the backend takes no JSON body here.
        {}
      ),
    placeholderData: (previous) => previous, // avoid flicker while re-fetching
  });
}
