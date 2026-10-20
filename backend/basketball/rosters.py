"""
Which NBA team a player is on NOW - the one answer every feature uses.

Current ESPN roster (basketball_players.team_id, database/nba_rosters.py)
when it's loaded; otherwise his latest box score. The box score alone is
wrong for anyone traded since he last played, and blank for rookies - the
opening-night bugs (empty rosters, unmatched prop lines).
"""
from sqlalchemy import desc


def current_teams(db, player_ids) -> dict:
    """{player_id: team_id} for these players (missing = on no team we know of)."""
    from basketball.models import Game, Player, PlayerGameStats
    ids = [int(p) for p in player_ids if p is not None]
    if not ids:
        return {}
    out = {pid: tid for pid, tid in db.query(Player.id, Player.team_id)
           .filter(Player.id.in_(ids), Player.team_id.isnot(None))}
    rostered = db.query(Player.id).filter(Player.team_id.isnot(None)).first() is not None
    rest = [i for i in ids if i not in out]
    if rest and not rostered:
        # Rosters never loaded: fall back to each player's latest box score.
        for pid, tid, _d in (db.query(PlayerGameStats.player_id, PlayerGameStats.team_id, Game.game_date)
                             .join(Game, PlayerGameStats.game_id == Game.id)
                             .filter(PlayerGameStats.player_id.in_(rest)).order_by(Game.game_date)):
            out[pid] = tid
    return out


def current_team(db, player_id):
    return current_teams(db, [player_id]).get(int(player_id)) if player_id is not None else None
