"""
NBA teammates out -> more minutes (item 27b; the model is core/absence.py).

Opportunity unit: MINUTES. A player's baseline is his average minutes in the
team's last WINDOW games that he played. A teammate counts as a possible
absence when he's in the rotation (played at least MIN_GAMES of those and
averages ROTATION_MIN minutes).

Who is out:
  backtest (as_of set)  who actually didn't play in that game, from the box
                        scores. That's a best-case view - the model is told
                        about absences it couldn't always have known pre-game
                        - so results from it are labelled as such.
  live (as_of None)     the injury feed (availability/): Out = 1.0,
                        Doubtful = 0.75. Questionable isn't priced - those
                        players are held out of featured picks instead (27d).
Walk-forward: every read is "before as_of", so a backtest can't see the game
it's predicting.

NEW ABSENCES ONLY (fresh_only, the default once enabled)
Measured 3 Nov 2026 with every absence counted: the minutes fit was good on
its own (held-out minutes MAE 5.18 -> 5.02, P=1.00) but projections got WORSE
(PTS dMAE +0.13 at x0.5, +0.33 at x1.0, bias up, P=0.00; REB and AST the
same). Most absences last several games, and the engine's recent-form and
minutes weighting already reflect them - boosting again double-counts. So a
teammate only counts as newly out if he played FRESH_MIN of the team's last
FRESH_GAMES games; a longer absence is already in the numbers.
"""
from collections import defaultdict
from contextvars import ContextVar
from datetime import date
from typing import List, Optional, Tuple

from sqlalchemy import desc, or_

from core import absence
from core.request_cache import session_memo

WINDOW = 10
MIN_GAMES = 3
ROTATION_MIN = 12.0
CEILING_MINUTES = 40.0
P_OUT = {"OUT": 1.0, "DOUBTFUL": 0.75}
FRESH_GAMES, FRESH_MIN = 3, 2
# Set only inside basketball/shadow.py (the D2 shadow test's frozen set). A
# context variable, so it never reaches another request.
_SHADOW_COEFFS: ContextVar = ContextVar("nba_shadow_coeffs", default=None)


@session_memo
def team_games(db, team_id: int, before: date, n: int = WINDOW) -> list:
    from basketball.models import Game
    return [g for (g,) in db.query(Game.id).filter(
        or_(Game.home_team_id == team_id, Game.away_team_id == team_id),
        Game.game_date < before, Game.home_team_score.isnot(None),
    ).order_by(desc(Game.game_date)).limit(n).all()]


@session_memo
def window(db, team_id: int, before: date) -> dict:
    """{player_id: (games played, average minutes when playing)} over the team's last WINDOW games."""
    from basketball.models import PlayerGameStats as S
    ids = team_games(db, team_id, before)
    if not ids:
        return {}
    acc = defaultdict(list)
    for pid, mins in db.query(S.player_id, S.minutes_played).filter(
            S.game_id.in_(ids), S.team_id == team_id, S.minutes_played > 0):
        acc[pid].append(float(mins))
    return {pid: (len(v), sum(v) / len(v)) for pid, v in acc.items()}


@session_memo
def recent_counts(db, team_id: int, before: date) -> dict:
    """{player_id: games played} in the team's last FRESH_GAMES games."""
    from basketball.models import PlayerGameStats as S
    ids = team_games(db, team_id, before, FRESH_GAMES)
    out = defaultdict(int)
    for (pid,) in db.query(S.player_id).filter(S.game_id.in_(ids), S.team_id == team_id, S.minutes_played > 0):
        out[pid] += 1
    return dict(out)


@session_memo
def positions(db, player_ids: tuple) -> dict:
    from basketball.models import Player
    return {pid: (pos, name) for pid, pos, name in
            db.query(Player.id, Player.position, Player.full_name).filter(Player.id.in_(list(player_ids)))}


def played_in(db, team_id: int, game_date: date) -> Optional[set]:
    """Players with minutes for this team on this date; None if the game isn't on file."""
    from basketball.models import Game, PlayerGameStats as S
    g = db.query(Game.id).filter(or_(Game.home_team_id == team_id, Game.away_team_id == team_id),
                                 Game.game_date == game_date).first()
    if g is None:
        return None
    return {pid for (pid,) in db.query(S.player_id).filter(S.game_id == g[0], S.team_id == team_id,
                                                           S.minutes_played > 0)}


def mates_for(db, team_id: int, game_date: date, as_of=None, fresh_only=True) -> List[absence.Mate]:
    before = as_of or game_date
    win = window(db, team_id, before)
    if not win:
        return []
    info = positions(db, tuple(sorted(win)))
    if as_of is not None:
        played = played_in(db, team_id, game_date)
        out = {} if played is None else {pid: 1.0 for pid in win if pid not in played}
    else:
        from availability import status as avail
        cur = avail.current(db, "nba", list(win))
        out = {int(ref): P_OUT.get(st["status"], 0.0) for ref, st in cur.items()}
    recent = recent_counts(db, team_id, before) if fresh_only else {}
    mates = []
    for pid, (n, avg) in win.items():
        pos, name = info.get(pid, (None, None))
        rotation = n >= MIN_GAMES and avg >= ROTATION_MIN
        if fresh_only and out.get(pid) and recent.get(pid, 0) < FRESH_MIN:
            continue                        # out for a while: already in everyone's recent form
        mates.append(absence.Mate(ref=str(pid), base=avg, pos=pos, name=name,
                                  p_out=out.get(pid, 0.0) if rotation else 0.0))
    return mates


def boost(db, player_id: int, team_id: Optional[int], game_date: Optional[date], as_of=None,
          coeffs: Optional[absence.Coeffs] = None, fresh_only: bool = True) -> Tuple[float, list, float]:
    """(minutes factor, [{name, status}] of absent teammates, sd factor) for one player-game."""
    if team_id is None or game_date is None:
        return 1.0, [], 1.0
    c = coeffs or _SHADOW_COEFFS.get() or absence.load("nba_fresh" if fresh_only else "nba")
    if c.ceiling is None:
        c.ceiling = CEILING_MINUTES
    mates = mates_for(db, team_id, game_date, as_of, fresh_only)
    me = next((m for m in mates if m.ref == str(player_id)), None)
    if me is None:
        return 1.0, [], 1.0
    f, absent = absence.factor(me, mates, c)
    who = [{"player_id": a.ref, "name": a.name or a.ref, "status": "Out" if a.p_out >= 1 else "Doubtful"}
           for a in absent if a.p_out > 0]
    return f, who, absence.sd_factor(f, c)
