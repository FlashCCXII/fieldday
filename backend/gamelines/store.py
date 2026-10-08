"""
Upserts into the league-generic tables, keyed on the source's own ids - so
re-running a seeder updates rows in place and our ids (which bets point at)
never change. Never truncates (see gamelines/models.py).
"""
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam

# Scores may legitimately go back to NULL (a postponed game re-scheduled).
_NULLABLE = {"home_score", "away_score", "home_score_reg", "away_score_reg", "decided_in"}


def upsert(db, model, keys: dict, values: dict):
    row = db.query(model).filter_by(**keys).one_or_none()
    if row is None:
        row = model(**keys, **values)
        db.add(row)
    else:
        for k, v in values.items():
            if v is not None or k in _NULLABLE:
                setattr(row, k, v)
    return row


def detach_unrostered(db, league: str, rostered_ids, log=print) -> int:
    """
    After a COMPLETE current-roster refresh: anyone in this league not on a
    roster now (unsigned, retired, waived, in the minors) has no team, so he
    stops appearing on last season's club. Only call when every team's roster
    loaded - a partial refresh would strip whole teams.
    """
    q = (db.query(LeaguePlayer).filter(LeaguePlayer.league == league, LeaguePlayer.team_id.isnot(None),
                                       ~LeaguePlayer.id.in_(list(rostered_ids) or [-1])))
    n = 0
    for p in q:
        p.team_id = None
        n += 1
    db.commit()
    log(f"  {n} players no longer on a {league.upper()} roster - team cleared")
    return n


class Cache:
    """ext_id -> our id, per league, filled as rows are written."""

    def __init__(self, db, league):
        self.db, self.league = db, league
        self.teams = {t.ext_id: t for t in db.query(LeagueTeam).filter_by(league=league)}
        self.players = {p.ext_id: p for p in db.query(LeaguePlayer).filter_by(league=league)}

    def team(self, ext_id, **values):
        ext_id = str(ext_id)
        row = self.teams.get(ext_id)
        if row is None:
            row = LeagueTeam(league=self.league, ext_id=ext_id, **values)
            self.db.add(row)
            self.db.flush()
            self.teams[ext_id] = row
        else:
            for k, v in values.items():
                if v is not None:
                    setattr(row, k, v)
        return row

    def player(self, ext_id, **values):
        ext_id = str(ext_id)
        row = self.players.get(ext_id)
        if row is None:
            row = LeaguePlayer(league=self.league, ext_id=ext_id, **values)
            self.db.add(row)
            self.db.flush()
            self.players[ext_id] = row
        else:
            for k, v in values.items():
                if v is not None:
                    setattr(row, k, v)
        return row

    def game(self, ext_id, **values):
        row = upsert(self.db, LeagueGame, {"league": self.league, "ext_id": str(ext_id)}, values)
        self.db.flush()
        return row

    def stat(self, game_id, player_id, **values):
        return upsert(self.db, LeaguePlayerGameStat,
                      {"league": self.league, "game_id": game_id, "player_id": player_id}, values)
