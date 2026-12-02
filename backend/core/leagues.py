"""
The league registry: one entry per league, and the only place that knows
which leagues exist.

Why LEAGUE and not sport
------------------------
Everything used to branch on `Sport.FOOTBALL` / `Sport.BASKETBALL`. That was
fine while each sport had exactly one league. College football breaks it on
day one - "FOOTBALL" no longer says which tables to read, which markets exist,
when the season is, or how a bet settles - and soccer (EPL + UCL, one sport,
two competitions with different calendars) breaks it again. So the unit is the
league. `Sport` survives only as the legacy column on old bets, mapped here.

Adding a league should mean adding an entry here plus the league's own data,
engine and settlement function - not another `elif` in main.py, bet linking,
bet resolution, the refresh workflow and the frontend. See
docs/EXPANSION-2026-09.md.

Status
------
`live` leagues are served by the API and listed by GET /leagues. `planned`
leagues are declared (so their calendars, odds keys and jobs are reviewable in
one place) but hidden until their data and engine exist.
"""

import os
from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional, Tuple

from .models import Bet, Sport

# (month, day) -> (month, day). Windows may wrap the new year.
SeasonWindow = Tuple[Tuple[int, int], Tuple[int, int]]


@dataclass(frozen=True)
class RefreshJob:
    """
    A data job for one league.

    cadence:
      "daily"    - once a day with the main refresh (results, box scores,
                   settlement). Every league has one.
      "pregame"  - inputs that only exist shortly before start: MLB lineups
                   and probable pitchers (~2-4h), soccer team sheets (~1h).
                   `lead_hours` says how far ahead of the first start to run.
      "cron"     - a fixed schedule of its own (NFL injury reports, which are
                   published on a weekly rhythm), in `cron`.
    """
    name: str
    cadence: str
    lead_hours: Optional[float] = None
    cron: Optional[str] = None


@dataclass(frozen=True)
class League:
    id: str                       # URL and storage key: "nfl", "cfb", "epl"...
    name: str                     # "NFL", "College Football"
    short_name: str               # "NFL", "CFB" - the league switcher label
    sport: str                    # "football", "basketball", "baseball", "soccer"
    status: str                   # "live" | "planned"
    season: SeasonWindow          # regular season through the final, roughly
    # Market families this league offers. "player" means player props exist.
    markets: Tuple[str, ...]
    jobs: Tuple[RefreshJob, ...]
    # The Odds API sport key. Coverage differs per league (props are
    # per-event and not carried everywhere), so which markets the provider
    # has lives here as data, not as an `if` in the ingestion job.
    odds_key: Optional[str] = None
    odds_markets: Tuple[str, ...] = ("h2h", "spreads", "totals")
    # Legacy Sport enum value on bets placed before `league` existed.
    legacy_sport: Optional[Sport] = None
    # Where its data lives: "legacy" = the NFL/NBA-shaped tables in football/
    # and basketball/; "gamelines" = the league-generic tables and engine in
    # gamelines/ (CFB, and the soccer/MLB game lines to come).
    storage: str = "legacy"
    notes: str = ""

    def in_season(self, on: date) -> bool:
        (sm, sd), (em, ed) = self.season
        start, end, today = (sm, sd), (em, ed), (on.month, on.day)
        if start <= end:
            return start <= today <= end
        return today >= start or today <= end        # wraps the new year

    def season_starts(self, on: date) -> Optional[date]:
        """The next season's first day, or None while one is on (the Games page's "Back in March")."""
        if self.in_season(on):
            return None
        (sm, sd), _ = self.season
        start = date(on.year, sm, sd)
        return start if start > on else date(on.year + 1, sm, sd)

    @property
    def has_player_markets(self) -> bool:
        return "player" in self.markets


DAILY = RefreshJob("results", "daily")

LEAGUES: Dict[str, League] = {
    "nfl": League(
        id="nfl", name="NFL", short_name="NFL", sport="football", status="live",
        season=((9, 1), (2, 15)),
        markets=("player", "team"),
        jobs=(DAILY,
              # The injury report moves Wed-Sat and again before Sunday games.
              RefreshJob("injuries", "cron", cron="0 22 * * 3,4,5,6"),
              RefreshJob("injuries", "cron", cron="0 15 * * 0")),
        odds_key="americanfootball_nfl",
        legacy_sport=Sport.FOOTBALL,
    ),
    "cfb": League(
        id="cfb", name="College Football", short_name="CFB", sport="football", status="live",
        season=((8, 20), (1, 20)),
        markets=("player", "team"),             # player props from CFBD box scores (Dec 2026)
        jobs=(DAILY,),
        odds_key="americanfootball_ncaaf",
        storage="gamelines",
        notes="Game lines from opponent-adjusted ratings; player props from CFBD box scores.",
    ),
    "nba": League(
        id="nba", name="NBA", short_name="NBA", sport="basketball", status="live",
        season=((10, 20), (6, 20)),
        markets=("player", "team"),
        jobs=(DAILY,),
        odds_key="basketball_nba",
        legacy_sport=Sport.BASKETBALL,
    ),
    # --- Planned: declared so calendars, jobs and odds keys are reviewable in
    # one place. Not served until their data and engines exist. -------------
    "wnba": League(
        id="wnba", name="WNBA", short_name="WNBA", sport="basketball", status="live",
        season=((5, 1), (10, 31)),
        markets=("player", "team"),
        jobs=(DAILY,),
        odds_key="basketball_wnba",
        storage="gamelines",
        notes="ESPN public API: schedule incl. playoffs, box scores, rosters.",
    ),
    "mlb": League(
        id="mlb", name="MLB", short_name="MLB", sport="baseball", status="live",
        season=((3, 20), (11, 5)),
        markets=("player", "team"),
        jobs=(DAILY,),
        odds_key="baseball_mlb",
        storage="gamelines",
        notes="Runs model + batter/pitcher props; MLB Stats API. Probable pitchers refresh daily.",
    ),
    # Soccer: one seeder (database/soccer_seeder.py) loads every competition,
    # so only EPL carries the job; the rest share its data and ratings pool.
    "nhl": League(
        id="nhl", name="NHL", short_name="NHL", sport="hockey", status="live",
        season=((10, 1), (6, 30)),
        markets=("player", "team"),
        jobs=(DAILY,),
        odds_key="icehockey_nhl",
        storage="gamelines",
        notes="Poisson goal model; players and box scores from the NHL's public API.",
    ),
    "epl": League(
        id="epl", name="Premier League", short_name="EPL", sport="soccer", status="live",
        season=((8, 10), (5, 31)),
        markets=("player", "team"),
        jobs=(DAILY,),
        odds_key="soccer_epl",
        storage="gamelines",
        odds_markets=("h2h", "totals"),
        notes="Poisson goal model; football-data.org fixtures; player props from ESPN match stats.",
    ),
    "laliga": League(
        id="laliga", name="La Liga", short_name="La Liga", sport="soccer", status="live",
        season=((8, 10), (5, 31)), markets=("player", "team"), jobs=(),
        odds_key="soccer_spain_la_liga", storage="gamelines", odds_markets=("h2h", "totals"),
    ),
    "bundesliga": League(
        id="bundesliga", name="Bundesliga", short_name="Bundesliga", sport="soccer", status="live",
        season=((8, 15), (5, 31)), markets=("player", "team"), jobs=(),
        odds_key="soccer_germany_bundesliga", storage="gamelines", odds_markets=("h2h", "totals"),
    ),
    "seriea": League(
        id="seriea", name="Serie A", short_name="Serie A", sport="soccer", status="live",
        season=((8, 15), (5, 31)), markets=("player", "team"), jobs=(),
        odds_key="soccer_italy_serie_a", storage="gamelines", odds_markets=("h2h", "totals"),
    ),
    "ligue1": League(
        id="ligue1", name="Ligue 1", short_name="Ligue 1", sport="soccer", status="live",
        season=((8, 10), (5, 31)), markets=("player", "team"), jobs=(),
        odds_key="soccer_france_ligue_one", storage="gamelines", odds_markets=("h2h", "totals"),
    ),
    "ucl": League(
        id="ucl", name="Champions League", short_name="UCL", sport="soccer", status="live",
        season=((9, 10), (6, 5)), markets=("player", "team"), jobs=(),
        odds_key="soccer_uefa_champs_league", storage="gamelines", odds_markets=("h2h", "totals"),
        notes="Rated together with the domestic leagues (gamelines/sports.py pool).",
    ),
    "worldcup": League(
        id="worldcup", name="World Cup", short_name="WC", sport="soccer", status="planned",
        season=((6, 1), (7, 31)), markets=("team",), jobs=(),
        odds_key="soccer_fifa_world_cup", storage="gamelines", odds_markets=("h2h", "totals"),
        notes="Turn live in a tournament year.",
    ),
    "euro": League(
        id="euro", name="Euros", short_name="EURO", sport="soccer", status="planned",
        season=((6, 1), (7, 31)), markets=("team",), jobs=(),
        odds_key="soccer_uefa_european_championship", storage="gamelines", odds_markets=("h2h", "totals"),
        notes="Turn live in a tournament year.",
    ),
}

LEGACY_SPORT_TO_LEAGUE = {lg.legacy_sport: lg.id for lg in LEAGUES.values() if lg.legacy_sport}


def get(league_id: str) -> League:
    try:
        return LEAGUES[(league_id or "").lower()]
    except KeyError:
        raise ValueError(f"Unknown league {league_id!r}") from None


def _preview() -> set:
    """
    Planned leagues to serve anyway, from FIELDDAY_PREVIEW_LEAGUES ("cfb" or
    "cfb,epl"). For trying a league locally, or on a staging deploy, before
    flipping its status to "live" for everyone.
    """
    raw = os.getenv("FIELDDAY_PREVIEW_LEAGUES", "")
    return {x.strip().lower() for x in raw.split(",") if x.strip()}


def live() -> Tuple[League, ...]:
    preview = _preview()
    return tuple(lg for lg in LEAGUES.values() if lg.status == "live" or lg.id in preview)


def is_live(league_id: str) -> bool:
    lg = LEAGUES.get((league_id or "").lower())
    return bool(lg and (lg.status == "live" or lg.id in _preview()))


def league_id_for_bet(bet: Bet) -> Optional[str]:
    """The bet's league: the `league` column, else derived from legacy `sport`."""
    if getattr(bet, "league", None):
        return bet.league
    sport = bet.sport
    if isinstance(sport, str):
        try:
            sport = Sport(sport)
        except ValueError:
            return None
    return LEGACY_SPORT_TO_LEAGUE.get(sport)
