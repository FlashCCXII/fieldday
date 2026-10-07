"""
What a defence allows to each position and role, schedule-adjusted (item 3d).

Audit of what was there (core/defense.py + projection_engine._defense_multiplier):

  granularity   TEAM level. Every receiving market - a WR1's yards, a TE's
                catches, a back's targets - keyed off the same column,
                passing_yards_allowed. Rushing markets off rushing_yards_allowed.
  window        the defence's last 4 games, recency-weighted (half_life).
  schedule      NOT adjusted. Raw yards allowed per game, so a defence that
                has just faced three elite passing games looks bad.
  shrinkage     n/(n+4) toward the league average - never toward the
                defence's own prior season, so week 1-3 numbers are mostly
                noise pulled toward "average" rather than toward what it was.
  vol vs eff    not separated (per-game totals; the docstring argues game
                script belongs in the forecast).

This module is the position-level replacement, chosen with
NFLProjectionConfig.defense_mode = "position" (it REPLACES the team factor,
never stacks on it):

  * Buckets: QB, RB, WR1, WR2+ (the rest of the rotation), TE. Who was WR1 in
    a past game is decided by PRE-GAME target baselines (point-in-time, never
    by who got the targets that day - that would pick the bucket by the
    outcome being measured).
  * Schedule-adjusted: each past game counts as how far the opposing players
    finished above or below their OWN baseline (their recency-weighted
    average going into that game), summed per bucket. A defence that faced
    three elite WR1s is compared to what those WR1s usually do.
  * Shrunk twice: the prior season's factor is regressed toward 1.0
    (prior_carry), and the current season moves away from it by n/(n+k) as
    games accumulate - the same lesson as the sd shrinkage fix.
  * Volume vs efficiency: yards = opportunities x yards per opportunity. Both
    factors are measured; `w_volume` sets how much of the volume (game-script)
    part is kept. The Vegas-total environment layer is off (measured harmful),
    so nothing else currently carries volume; if it is switched on, lower
    w_volume rather than counting script twice.

Everything is as_of-aware, built from one in-memory pass over the player game
table (cached; rebuilt only when the table changes), because the backtest asks
thousands of these.
"""
import bisect
import time
from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, List, Optional

from sqlalchemy import func

STATS = ("pass_attempts", "pass_completions", "passing_yards", "passing_tds", "interceptions",
         "rushing_attempts", "rushing_yards", "rushing_tds",
         "targets", "receptions", "receiving_yards", "receiving_tds")
# Markets without their own split borrow the closest one.
ALIAS = {"longest_rush": "rushing_yards", "longest_reception": "receiving_yards",
         "longest_pass": "passing_yards"}
# The opportunity each stat is produced from.
VOLUME_OF = {"pass_completions": "pass_attempts", "passing_yards": "pass_attempts",
             "passing_tds": "pass_attempts", "interceptions": "pass_attempts",
             "rushing_yards": "rushing_attempts", "rushing_tds": "rushing_attempts",
             "receptions": "targets", "receiving_yards": "targets", "receiving_tds": "targets"}

BASELINE_GAMES = 8          # a player's own window going into a game
BASELINE_HALF_LIFE = 4.0
MIN_PRIOR_GAMES = 3         # fewer and he has no baseline to beat
# Who counts in each bucket: enough of a role that the baseline means something.
MIN_BASE = {"QB": ("pass_attempts", 15.0), "RB": ("touches", 5.0),
            "WR": ("targets", 2.0), "TE": ("targets", 1.5)}

BUCKET_LABEL = {"QB": "QBs", "RB": "RBs", "WR1": "WR1s", "WR2": "WR2s and WR3s", "TE": "TEs"}
GROUP_LABEL = {"QB": "QBs", "RB": "RBs", "WR": "WRs", "TE": "TEs"}
STAT_WORDS = {"pass_attempts": "pass attempts", "pass_completions": "completions",
              "passing_yards": "passing yards", "passing_tds": "passing TDs",
              "interceptions": "interceptions", "rushing_attempts": "carries",
              "rushing_yards": "rushing yards", "rushing_tds": "rushing TDs",
              "targets": "targets", "receptions": "receptions",
              "receiving_yards": "receiving yards", "receiving_tds": "receiving TDs"}

_REFRESH_SECONDS = 600


def season_of(d: date) -> int:
    return d.year if d.month >= 3 else d.year - 1


def _touches(row):
    return (row["rushing_attempts"] or 0) + (row["targets"] or 0)


def _weights(n, half_life):
    return [0.5 ** (i / half_life) for i in range(n)] if half_life else [1.0] * n


class Table:
    """The player game table, with each row's pre-game baselines and its
    bucket, aggregated per (defence, game, bucket)."""

    def __init__(self, rows: List[dict]):
        self.by_player: Dict[str, List[dict]] = defaultdict(list)
        for r in rows:
            self.by_player[r["player_id"]].append(r)
        for lst in self.by_player.values():
            lst.sort(key=lambda r: r["date"])
            self._baselines(lst)
        self.dates = {pid: [r["date"] for r in lst] for pid, lst in self.by_player.items()}

        # Bucket each appearance from pre-game baselines, per team-game.
        team_games: Dict[tuple, List[dict]] = defaultdict(list)
        for lst in self.by_player.values():
            for r in lst:
                team_games[(r["game_id"], r["team"])].append(r)
        # agg[(defence, bucket)] -> list of game records (date-sorted later)
        agg: Dict[tuple, Dict[int, dict]] = defaultdict(dict)
        raw: Dict[tuple, Dict[int, dict]] = defaultdict(dict)
        self.team_last_games: Dict[str, List[date]] = defaultdict(list)
        self.team_day_wrs: Dict[tuple, List[str]] = {}
        self._bucket_memo: Dict[tuple, Optional[str]] = {}
        self._rank_memo: Dict[tuple, dict] = {}
        for (game_id, team), players in team_games.items():
            if not players:
                continue
            opp, d, season = players[0]["opponent"], players[0]["date"], players[0]["season"]
            self.team_last_games[team].append(d)
            self.team_day_wrs[(team, d)] = [r["player_id"] for r in players if r["group"] == "WR"]
            for r in players:
                grp = r["group"]
                if grp in GROUP_LABEL:
                    rec = raw[(opp, grp)].setdefault(game_id, {"date": d, "season": season,
                                                               **{s: 0.0 for s in STATS}})
                    for s in STATS:
                        rec[s] += r[s] or 0
            for r, bucket in self._buckets(players):
                rec = agg[(opp, bucket)].setdefault(game_id, {"date": d, "season": season, "n": 0,
                                                              "a": defaultdict(float), "b": defaultdict(float),
                                                              "x": defaultdict(float)})
                rec["n"] += 1
                base = r["base"]
                for s in STATS:
                    rec["a"][s] += r[s] or 0
                    rec["b"][s] += base[s]
                    vol = VOLUME_OF.get(s)
                    if vol and base[vol] > 0:
                        # What he'd have produced on the opportunities he got.
                        rec["x"][s] += base[s] / base[vol] * (r[vol] or 0)
        self.agg = {k: sorted(v.values(), key=lambda g: g["date"]) for k, v in agg.items()}
        self.raw = {k: sorted(v.values(), key=lambda g: g["date"]) for k, v in raw.items()}
        for t in self.team_last_games:
            self.team_last_games[t] = sorted(set(self.team_last_games[t]))

    @staticmethod
    def _baselines(lst):
        w = _weights(BASELINE_GAMES, BASELINE_HALF_LIFE)
        for i, r in enumerate(lst):
            prev = [p for p in lst[max(0, i - BASELINE_GAMES):i] if (r["date"] - p["date"]).days <= 400][::-1]
            r["n_prior"] = len(prev)
            if not prev:
                r["base"] = {s: 0.0 for s in STATS}
                continue
            ws = w[:len(prev)]
            tot = sum(ws)
            r["base"] = {s: sum(wi * (p[s] or 0) for wi, p in zip(ws, prev)) / tot for s in STATS}

    @staticmethod
    def _eligible(r):
        rule = MIN_BASE.get(r["group"])
        if rule is None or r["n_prior"] < MIN_PRIOR_GAMES:
            return False
        key, floor = rule
        base = r["base"]
        v = base["rushing_attempts"] + base["targets"] if key == "touches" else base[key]
        return v >= floor

    def _buckets(self, players):
        el = [r for r in players if self._eligible(r)]
        qbs = sorted((r for r in el if r["group"] == "QB"), key=lambda r: -r["base"]["pass_attempts"])
        if qbs:
            yield qbs[0], "QB"
        for r in el:
            if r["group"] in ("RB", "TE"):
                yield r, r["group"]
        wrs = sorted((r for r in el if r["group"] == "WR"), key=lambda r: -r["base"]["targets"])
        for i, r in enumerate(wrs):
            yield r, "WR1" if i == 0 else "WR2"

    # --- the projected player's own bucket ------------------------------------

    def baseline(self, player_id, as_of: Optional[date]):
        lst = self.by_player.get(str(player_id)) or []
        i = bisect.bisect_left(self.dates.get(str(player_id), []), as_of) if as_of else len(lst)
        prev = lst[max(0, i - BASELINE_GAMES):i][::-1]
        if not prev:
            return None, None
        w = _weights(len(prev), BASELINE_HALF_LIFE)
        tot = sum(w)
        return prev[0], {s: sum(wi * (p[s] or 0) for wi, p in zip(w, prev)) / tot for s in STATS}

    def bucket_of(self, player_id, position, as_of, override_rank=None) -> Optional[str]:
        pos = "RB" if position == "FB" else position
        if pos in ("QB", "RB", "TE"):
            return pos
        if pos != "WR":
            return None
        if override_rank is not None:
            return "WR1" if override_rank == 1 else "WR2"
        key = (str(player_id), as_of)
        if key not in self._bucket_memo:
            self._bucket_memo[key] = self._wr_rank(str(player_id), as_of)
        return self._bucket_memo[key]

    def _wr_rank(self, player_id, as_of):
        latest, mine = self.baseline(player_id, as_of)
        if latest is None:
            return None
        team = latest["team"]
        # Teammates at WR who played in the team's last three games.
        days = [d for d in self.team_last_games.get(team, []) if as_of is None or d < as_of][-3:]
        mates = {pid for d in days for pid in self.team_day_wrs.get((team, d), []) if pid != player_id}
        for pid in mates:
            _, theirs = self.baseline(pid, as_of)
            if theirs and theirs["targets"] > mine["targets"]:
                return "WR2"
        return "WR1"


_STATE = {"table": None, "checked": 0.0, "signature": None, "since": None}


def _signature(db):
    from football.models import NFLPlayerGameStats as S
    return db.query(func.count(S.id), func.max(S.id)).one()


def _load(db, since: date) -> Table:
    from football.models import NFLGame, NFLPlayer, NFLPlayerGameStats as S
    cols = [getattr(S, s) for s in STATS]
    q = (db.query(S.player_id, S.team_abbr, S.game_id, S.offense_snaps, NFLGame.game_date, NFLGame.season,
                  NFLGame.home_team_abbr, NFLGame.away_team_abbr, NFLPlayer.position, NFLPlayer.team_abbr, *cols)
         .join(NFLGame, S.game_id == NFLGame.id).join(NFLPlayer, S.player_id == NFLPlayer.id)
         .filter(NFLGame.game_date >= since))
    rows = []
    for t in q.all():
        pid, team, gid, snaps, d, season, home, away, pos, cur_team = t[:10]
        team = team or cur_team
        if team not in (home, away):
            continue
        pos = (pos or "").upper()
        r = {"player_id": str(pid), "team": team, "game_id": gid, "date": d,
             "season": season or season_of(d), "opponent": away if team == home else home,
             "group": "RB" if pos == "FB" else pos}
        r.update({s: v for s, v in zip(STATS, t[10:])})
        if not snaps and not any(r[s] for s in STATS):
            continue                     # on the sheet, never on the field
        rows.append(r)
    return Table(rows)


def table(db, as_of: Optional[date] = None) -> Table:
    """The cached table, rebuilt when the stats table changes or when a
    request reaches back further than what's loaded."""
    need = (as_of or date.today()) - timedelta(days=800)
    now = time.time()
    st = _STATE
    stale = st["table"] is None or (st["since"] and need < st["since"])
    if not stale and now - st["checked"] > _REFRESH_SECONDS:
        st["checked"] = now
        sig = _signature(db)
        stale = sig != st["signature"]
        st["signature"] = sig
    if stale:
        since = min(need, st["since"]) if st["since"] and st["table"] is not None else need
        sig = st["signature"] if st["checked"] == now and st["signature"] else _signature(db)
        st.update(table=_load(db, since), since=since, signature=sig, checked=now)
    return st["table"]


def clear_cache():
    _STATE.update(table=None, checked=0.0, signature=None, since=None)


# --- the factor ------------------------------------------------------------------

def _ratio(games, num, den, stat, half_life):
    w = _weights(len(games), half_life)
    a = sum(wi * g[num][stat] for wi, g in zip(w, games))
    b = sum(wi * g[den][stat] for wi, g in zip(w, games))
    return a / b if b > 0 else None


def _vol_ratio(games, stat, half_life):
    vol = VOLUME_OF.get(stat, stat)
    w = _weights(len(games), half_life)
    a = sum(wi * g["a"][vol] for wi, g in zip(w, games))
    b = sum(wi * g["b"][vol] for wi, g in zip(w, games))
    return a / b if b > 0 else None


def _blend(current, prior, n, m, k, carry):
    """Prior season regressed toward 1, current season moving away from it
    as games accumulate."""
    p = 1.0 + ((prior or 1.0) - 1.0) * (m / (m + k)) * carry if prior is not None and m else 1.0
    if current is None or not n:
        return p
    return p + (current - p) * (n / (n + k))


def _part(games_cur, games_prior, measure, stat, cfg):
    hl = cfg.half_life
    if measure == "total":
        cur = _ratio(games_cur, "a", "b", stat, hl)
        pri = _ratio(games_prior, "a", "b", stat, None)
    elif measure == "eff":
        cur = _ratio(games_cur, "a", "x", stat, hl)
        pri = _ratio(games_prior, "a", "x", stat, None)
    else:
        cur = _vol_ratio(games_cur, stat, hl)
        pri = _vol_ratio(games_prior, stat, None)
    return _blend(cur, pri, len(games_cur), len(games_prior), cfg.dvp_k, cfg.dvp_prior_carry)


def factor(db, defense_abbr: str, bucket: str, stat_col: str, as_of: Optional[date], cfg):
    """(multiplier, n current-season games, detail) for this defence against
    this bucket in this stat. (1.0, 0, None) when unknown."""
    stat = ALIAS.get(stat_col, stat_col)
    if stat not in STATS or not bucket:
        return 1.0, 0, None
    t = table(db, as_of)
    games = t.agg.get((defense_abbr, bucket), [])
    if as_of is not None:
        games = games[:bisect.bisect_left([g["date"] for g in games], as_of)]
    season = season_of(as_of or date.today())
    cur = [g for g in games if g["season"] == season][::-1][:cfg.dvp_window]
    prior = [g for g in games if g["season"] == season - 1]
    if not cur and not prior:
        return 1.0, 0, None
    if VOLUME_OF.get(stat) and cfg.dvp_w_volume != 1.0:
        f = _part(cur, prior, "eff", stat, cfg) * _part(cur, prior, "vol", stat, cfg) ** cfg.dvp_w_volume
    elif stat not in VOLUME_OF and stat in ("targets", "rushing_attempts", "pass_attempts"):
        f = _part(cur, prior, "total", stat, cfg) ** cfg.dvp_w_volume
    else:
        f = _part(cur, prior, "total", stat, cfg)
    f = 1.0 + (f - 1.0) * cfg.w_defense
    f = max(cfg.defense_clip_low, min(cfg.defense_clip_high, f))
    return f, len(cur), {"bucket": bucket, "games": len(cur), "prior_games": len(prior)}


# --- the context line for the UI -----------------------------------------------------

def _ordinal(n):
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def context(db, defense_abbr: str, position: str, stat_col: str, as_of: Optional[date],
            games: int = 6, adjusted: Optional[float] = None, bucket: Optional[str] = None) -> Optional[dict]:
    """
    "Allows the 4th-most receiving yards to WRs (last 6 games)" - the raw
    per-game number DFS apps show, ranked across the league. The projection
    uses the schedule-adjusted factor; `adjusted` adds it to the line.
    """
    stat = ALIAS.get(stat_col, stat_col)
    group = "RB" if position == "FB" else position
    if stat not in STATS or group not in GROUP_LABEL:
        return None
    # QB rushing goes against "QBs"; receiving to a back against "RBs".
    t = table(db, as_of)
    season = season_of(as_of or date.today())

    def avg(team):
        recs = t.raw.get((team, group), [])
        recs = [g for g in recs if (as_of is None or g["date"] < as_of) and g["season"] == season][-games:]
        if len(recs) < 2:
            return None, 0
        return sum(g[stat] for g in recs) / len(recs), len(recs)

    key = (group, stat, as_of, games)
    vals = t._rank_memo.get(key)
    if vals is None:
        teams = {k[0] for k in t.raw if k[1] == group}
        vals = {tm: avg(tm) for tm in teams}
        vals = t._rank_memo[key] = {tm: v for tm, v in vals.items() if v[0] is not None}
    if defense_abbr not in vals or len(vals) < 8:
        return None
    mine, n = vals[defense_abbr]
    ordered = sorted(vals, key=lambda tm: -vals[tm][0])
    rank = ordered.index(defense_abbr) + 1
    total = len(ordered)
    most = rank <= (total + 1) // 2
    pos_rank = rank if most else total - rank + 1
    words = STAT_WORDS[stat]
    text = (f"Allows the {'most' if pos_rank == 1 and most else 'fewest' if pos_rank == 1 else _ordinal(pos_rank) + ('-most' if most else '-fewest')} "
            f"{words} to {GROUP_LABEL[group]} (last {n} games, {mine:.1f} per game)")
    note = None
    if adjusted is not None and abs(adjusted - 1.0) >= 0.02:
        who = BUCKET_LABEL.get(bucket or group, GROUP_LABEL[group])
        note = (f"Against what the {who} it faced usually get: "
                f"{'+' if adjusted > 1 else '−'}{abs(adjusted - 1) * 100:.0f}% (schedule-adjusted)")
    return {"text": text, "rank": rank, "of": total, "games": n, "per_game": round(mine, 1),
            "group": group, "stat": stat, "adjusted_note": note}
