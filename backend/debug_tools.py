# debug_tools.py
import sys
from sqlalchemy import create_engine, desc
from sqlalchemy.orm import sessionmaker
from basketball.models import Game, PlayerGameStats

DATABASE_URL = "postgresql://user:password@localhost:5432/field_day_db"
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

def debug_recent_games(player_id: int, stat_col: str = "assists"):
    session = SessionLocal()
    games = (
        session.query(PlayerGameStats, Game)
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(PlayerGameStats.player_id == player_id)
        .filter(PlayerGameStats.minutes_played > 0)  # ✅ exclude DNPs
        .order_by(desc(Game.game_date))
        .limit(10)
        .all()
    )
    session.close()

    if not games:
        print(f"No games found for player_id={player_id} with stat={stat_col}")
        return

    print(f"\nLast 10 games for player_id={player_id}, stat={stat_col} (excluding 0 minutes):")
    stat_values = []
    for pg, game in games:
        val = getattr(pg, stat_col, 0) or 0
        stat_values.append(val)
        opponent_id = game.away_team_id if game.home_team_id == pg.team_id else game.home_team_id
        print(f"Date: {game.game_date}, OpponentTeamId: {opponent_id}, {stat_col}={val}")

    avg_stat = sum(stat_values) / len(stat_values)
    print(f"\nAverage over last {len(stat_values)} valid games: {avg_stat:.2f}")
    print(f"Values: {stat_values}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python debug_tools.py <player_id> [stat_col]")
        sys.exit(1)
    
    player_id = int(sys.argv[1])
    stat_col = sys.argv[2] if len(sys.argv) > 2 else "assists"
    debug_recent_games(player_id, stat_col)
