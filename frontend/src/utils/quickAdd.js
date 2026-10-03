// src/utils/quickAdd.js
//
// Slip selections built straight from what a card already shows, so a pick
// or a Game Radar team can go on the slip in one tap - no panel to open.
// Same shape the game pages build (MatchupPage / GameLinesPage handleAdd).

/** A Top Pick -> a player selection at the pick's line and side. */
export function selectionFromPick(pick) {
  return {
    league: pick.league,
    gameId: pick.game_id,
    gameDate: pick.game_date ?? null,
    matchupLabel: pick.matchup ?? null,
    kind: "player",
    subjectId: pick.player_id,
    subjectName: pick.player_name,
    teamAbbr: pick.team_abbr ?? null,
    teamColor: pick.team_color ?? null,
    headshotUrl: pick.headshot_url ?? null,
    opponentTeamId: pick.opponent_team_id,
    isHome: pick.is_home,
    prop: pick.prop,
    projected: pick.projected ?? null,
    line: String(pick.line),
    direction: pick.direction,
  };
}

/**
 * A Game Radar item -> a team selection. Moneyline: "to win". Spread: this
 * team at the posted spread, written the way a book quotes it (-3 = favoured
 * by 3). Totals have no side to take, so they return null (open the game).
 */
export function selectionFromRadar(league, sport, item) {
  const g = item.game;
  const home = item.side === "home";
  const base = {
    league, sport,
    gameId: g.game_id,
    gameDate: g.game_date ?? null,
    matchupLabel: `${g.away_team_abbr ?? g.away_team_name} @ ${g.home_team_abbr ?? g.home_team_name}`,
    kind: "team",
    subjectId: item.team_id,
    subjectName: item.team_name,
    teamAbbr: home ? g.home_team_abbr : g.away_team_abbr,
    teamBrand: home ? g.home_brand : g.away_brand,
    teamColor: (home ? g.home_brand : g.away_brand)?.color ?? null,
    headshotUrl: null,
    opponentTeamId: home ? g.away_team_id : g.home_team_id,
    isHome: home,
    projected: null,
    direction: "OVER",
  };
  if (item.market === "MONEYLINE") return { ...base, prop: "MONEYLINE", line: "0" };
  if (item.market === "SPREAD" && g.spread_line != null) {
    const teamMargin = home ? Number(g.spread_line) : -Number(g.spread_line);
    const book = -teamMargin;
    return { ...base, prop: "SPREAD", line: String(Object.is(book, -0) ? 0 : book) };
  }
  return null;
}

/**
 * A tracked bet (BetOut) -> a slip selection, for copying someone's lineup.
 * `line` overrides the original (copy-check's current posted line). Stored
 * spreads are margins; the slip holds them book style.
 */
export function selectionFromBet(bet, line = bet.line) {
  const spread = String(bet.prop_type).toUpperCase() === "SPREAD";
  const shown = spread ? -Number(line) || 0 : Number(line);
  return {
    league: bet.league,
    sport: String(bet.sport || "").toLowerCase(),
    gameId: bet.game_ref,
    gameDate: bet.game_date ?? null,
    matchupLabel: null,
    kind: bet.subject_kind || "player",
    subjectId: bet.subject_ref,
    subjectName: bet.player_name || bet.team_name,
    teamAbbr: bet.team_brand?.abbr ?? null,
    teamBrand: bet.subject_kind === "team" ? bet.team_brand ?? null : null,
    teamColor: bet.team_brand?.color ?? null,
    headshotUrl: bet.headshot_url ?? null,
    opponentTeamId: bet.opponent_team_id,
    isHome: bet.is_home,
    prop: bet.prop_type,
    projected: null,
    line: String(shown),
    direction: bet.direction,
  };
}
