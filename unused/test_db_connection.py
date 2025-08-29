# test_db_connection.py
import sys
import os

# Add the parent directory ('backend') to the path to allow imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.db_updater import SessionLocal
# Import the model we want to test
from basketball.models import Team, Player, PlayerGameStats 

print("--- Starting Database Connection Test ---")

db = SessionLocal()

try:
    # 1. Test Team Query
    print("\nQuerying first 5 teams...")
    teams = db.query(Team).limit(5).all()
    if teams:
        print("Successfully fetched teams.")
        for team in teams:
            print(f"  - ID: {team.id}, Name: {team.full_name}")
    else:
        print("Could not fetch teams.")

    # 2. Test PlayerGameStats Query
    print("\nQuerying first 5 player stat lines...")
    stats = db.query(PlayerGameStats).limit(5).all()
    if stats:
        print("Successfully fetched player stats.")
        for stat in stats:
            print(f"  - Player ID: {stat.player_id}, Game ID: {stat.game_id}, Points: {stat.points}")
    else:
        print("Could not fetch player stats. Check the 'PlayerGameStats' model mapping.")
        
    print("\n--- Test Complete: Connection and model mappings appear to be working! ---")

except Exception as e:
    print(f"\n--- An error occurred during the test ---")
    print(f"Error: {e}")

finally:
    db.close()