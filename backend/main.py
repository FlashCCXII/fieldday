# main.py
# Fully updated FastAPI server with basketball & football support

import sys
import os
from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks, status, Query, Header
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy import desc, func
from fastapi.middleware.cors import CORSMiddleware

# Path for sibling folder imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Database
from database.base import Base
from database.db_updater import SessionLocal, engine
from database import data_seeder

# Models
from basketball.models import Player, Team, Game, PlayerGameStats, TeamGameStats
from basketball.projection_engine import get_player_projection, VALID_STATS as PLAYER_VALID_STATS
from basketball.team_projection_engine import get_team_projection, VALID_STATS as TEAM_VALID_STATS
from football.models import NFLPlayer, NFLTeam
from football.projection_engine import get_nfl_player_projection, NFL_VALID_PLAYER_STATS as NFL_VALID_PLAYER_STATS
from football.team_projection_engine import get_nfl_team_projection, NFL_VALID_TEAM_STATS as NFL_VALID_TEAM_STATS
from core.models import User, Bet
from core.firebase_auth import FirebaseAuthService

# Schemas
from core.schemas import (
    BetCreate, BetOut, Likelihood
)
from basketball.schemas import (
    NBAPlayerBase, NBATeamBase, NBAPlayerProjectionResponse, NBATeamProjectionResponse,
    NBAPlayerProjectionSummary, NBATeamProjectionSummary
)
from football.schemas import (
    NFLPlayerBase, NFLTeamBase, NFLPlayerProjectionResponse, NFLTeamProjectionResponse, NFLPlayerProjectionSummary, NFLTeamProjectionSummary
)

# Create tables
Base.metadata.create_all(bind=engine)

# FastAPI app
app = FastAPI(
    title="Field Day Sports API",
    description="API for calculating sports betting projections.",
    version="1.0.0"
)

# CORS
origins = [
    "http://localhost",
    "http://localhost:5173",
    "https://field-day-frontend.vercel.app",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_origin_regex=r"https:\/\/.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Dependencies ---
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def get_current_user(
    authorization: str = Header(None), 
    db: Session = Depends(get_db)
):
    """
    Get current user from Firebase token
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = authorization.split(" ")[1]
    
    try:
        # Verify Firebase token and get user data
        user_data = FirebaseAuthService.get_user_from_token(token)
        print(f"✅ Token verified, user data: {user_data}")
        
        # Create or get user from database
        user = FirebaseAuthService.create_or_get_user(user_data, db)
        print(f"✅ User found/created: {user.id}, {user.email}")
        
        return user
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Authentication failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )

# --- Root ---
@app.get("/")
def read_root():
    return {"message": "Welcome to the Field Day Sports API"}

# --- Debug ---
@app.post("/debug/auth")
def debug_auth(authorization: str = Header(None)):
    """Debug endpoint to test Firebase token verification"""
    if not authorization or not authorization.startswith("Bearer "):
        return {"error": "No authorization header or invalid format"}
    
    token = authorization.split(" ")[1]
    
    try:
        user_data = FirebaseAuthService.get_user_from_token(token)
        return {"success": True, "user": user_data}
    except Exception as e:
        return {"error": str(e), "type": type(e).__name__}

# --- User & Auth ---
# Note: Authentication is now handled by Firebase on the frontend
# The backend only verifies Firebase tokens

# --- Bet Tracking ---
@app.post("/bets", response_model=BetOut)
def track_new_bet(bet: BetCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bet_data = bet.model_dump(exclude_unset=True)
    new_bet = Bet(**bet_data, user_id=current_user.id)
    db.add(new_bet)
    db.commit()
    db.refresh(new_bet)

    bet_response = BetOut.model_validate(new_bet)

    # Attach names
    if new_bet.basketball_player_id:
        player = db.query(Player).filter(Player.id == new_bet.basketball_player_id).first()
        bet_response.player_name = player.full_name if player else "Unknown Player"
    elif new_bet.nfl_player_id:
        player = db.query(NFLPlayer).filter(NFLPlayer.id == new_bet.nfl_player_id).first()
        bet_response.player_name = player.display_name if player else "Unknown Player"

    if new_bet.basketball_team_id:
        team = db.query(Team).filter(Team.id == new_bet.basketball_team_id).first()
        bet_response.team_name = team.full_name if team else "Unknown Team"
    elif new_bet.nfl_team_id:
        team = db.query(NFLTeam).filter(NFLTeam.id == new_bet.nfl_team_id).first()
        bet_response.team_name = team.team_name if team else "Unknown Team"

    if new_bet.opponent_team_id:
        opponent = db.query(Team).filter(Team.id == new_bet.opponent_team_id).first()
        if not opponent:
            opponent = db.query(NFLTeam).filter(NFLTeam.id == new_bet.opponent_team_id).first()
        bet_response.opponent_name = getattr(opponent, "full_name", getattr(opponent, "team_name", "Unknown Opponent"))

    return bet_response

@app.get("/bets/me", response_model=List[BetOut])
def read_user_bets(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bets = db.query(Bet).filter(Bet.user_id == current_user.id).order_by(desc(Bet.created_at)).all()
    response_bets = []
    for bet in bets:
        bet_response = BetOut.model_validate(bet)
        if bet.basketball_player_id:
            player = db.query(Player).filter(Player.id == bet.basketball_player_id).first()
            bet_response.player_name = player.full_name if player else "Unknown Player"
        elif bet.nfl_player_id:
            player = db.query(NFLPlayer).filter(NFLPlayer.id == bet.nfl_player_id).first()
            bet_response.player_name = player.display_name if player else "Unknown Player"

        if bet.basketball_team_id:
            team = db.query(Team).filter(Team.id == bet.basketball_team_id).first()
            bet_response.team_name = team.full_name if team else "Unknown Team"
        elif bet.nfl_team_id:
            team = db.query(NFLTeam).filter(NFLTeam.id == bet.nfl_team_id).first()
            bet_response.team_name = team.team_name if team else "Unknown Team"

        if bet.opponent_team_id:
            opponent = db.query(Team).filter(Team.id == bet.opponent_team_id).first()
            if not opponent:
                opponent = db.query(NFLTeam).filter(NFLTeam.id == bet.opponent_team_id).first()
            bet_response.opponent_name = getattr(opponent, "full_name", getattr(opponent, "team_name", "Unknown Opponent"))
        response_bets.append(bet_response)
    return response_bets

# --- Basketball Data ---
@app.get("/players", response_model=List[NBAPlayerBase])
def get_all_players(db: Session = Depends(get_db)):
    five_years_ago = datetime.now().date() - timedelta(days=5*365)
    recent_player_ids = db.query(PlayerGameStats.player_id).join(Game).filter(Game.game_date >= five_years_ago).distinct()
    players = db.query(Player).filter(Player.id.in_(recent_player_ids)).all()
    return players

@app.get("/teams", response_model=List[NBATeamBase])
def get_all_teams(db: Session = Depends(get_db)):
    CURRENT_TEAMS_ABBREV = [
        'ATL','BOS','BKN','CHA','CHI','CLE','DAL','DEN','DET','GSW',
        'HOU','IND','LAC','LAL','MEM','MIA','MIL','MIN','NOP','NYK',
        'OKC','ORL','PHI','PHX','POR','SAC','SAS','TOR','UTA','WAS'
    ]
    teams = db.query(Team).filter(func.trim(Team.abbreviation).in_(CURRENT_TEAMS_ABBREV)).order_by(Team.full_name).all()
    return teams

# --- Football Data ---
@app.get("/nfl/players", response_model=List[NFLPlayerBase])
def get_all_nfl_players(db: Session = Depends(get_db)):
    return db.query(NFLPlayer).all()

@app.get("/nfl/teams", response_model=List[NFLTeamBase])
def get_all_nfl_teams(db: Session = Depends(get_db)):
    return db.query(NFLTeam).all()

# --- Basketball Projections ---
@app.post("/projections/player", response_model=NBAPlayerProjectionResponse)
def create_player_projection(player_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    proj = get_player_projection(db, player_id, opponent_team_id, prop_type, is_home, line, direction)
    if "error" in proj:
        raise HTTPException(status_code=404, detail=proj["error"])
    return proj

@app.get("/projections/summary", response_model=NBAPlayerProjectionSummary)
def get_player_projection_summary(player_id: int, opponent_team_id: int, is_home: bool, db: Session = Depends(get_db)):
    summary = {}
    for prop_key in PLAYER_VALID_STATS.keys():
        proj = get_player_projection(db, player_id, opponent_team_id, prop_key, is_home=is_home)
        if "error" not in proj:
            summary_key = prop_key.upper().replace('_MADE', 'M').replace('_ATTEMPTED','A')
            summary[summary_key] = proj.get("projected_stat")
    return summary

@app.post("/team-projections", response_model=NBATeamProjectionResponse)
def create_team_projection(team_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    proj = get_team_projection(db, team_id, opponent_team_id, prop_type, is_home, line, direction)
    if "error" in proj:
        raise HTTPException(status_code=404, detail=proj["error"])
    return proj

@app.get("/team-projections/summary", response_model=NBATeamProjectionSummary)
def get_team_projection_summary(team_id: int, opponent_team_id: int, is_home: bool, db: Session = Depends(get_db)):
    summary = {}
    for prop_key in TEAM_VALID_STATS.keys():
        proj = get_team_projection(db, team_id, opponent_team_id, prop_key, is_home=is_home)
        if "error" not in proj:
            if prop_key == 'MONEYLINE':
                summary[prop_key] = proj.get("analysis", {}).get("winner_name")
            else:
                summary[prop_key] = proj.get("projected_stat")
    return summary

# --- Football Projections ---
@app.post("/nfl/projections/player", response_model=NFLPlayerProjectionResponse)
def create_nfl_player_projection(player_id: str, opponent_team_id: int, prop_type: str, is_home: bool = True, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    proj = get_nfl_player_projection(db, player_id, opponent_team_id, prop_type, is_home, line, direction)
    if "error" in proj:
        raise HTTPException(status_code=404, detail=proj["error"])
    return proj

@app.post("/nfl/projections/team", response_model=NFLTeamProjectionResponse)
def create_nfl_team_projection(team_id: int, opponent_team_id: int, prop_type: str, is_home: bool = True, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    proj = get_nfl_team_projection(db, team_id, opponent_team_id, prop_type, is_home, line, direction)
    if "error" in proj:
        raise HTTPException(status_code=404, detail=proj["error"])
    return proj

# NFL Summary endpoints (similar to NBA)
@app.get("/nfl/projections/summary/player", response_model=NFLPlayerProjectionSummary)
def get_nfl_player_projection_summary(player_id: str, opponent_team_id: int, is_home: bool = True, db: Session = Depends(get_db)):
    summary = {}
    for prop_key in NFL_VALID_PLAYER_STATS.keys():
        try:
            proj = get_nfl_player_projection(db, player_id, opponent_team_id, prop_key, is_home)
            if hasattr(proj, 'projected_stat'):
                summary[prop_key] = proj.projected_stat
        except Exception as e:
            print(f"Error getting projection for {prop_key}: {e}")
            continue
    return summary

@app.get("/nfl/projections/summary/team", response_model=NFLTeamProjectionSummary)
def get_nfl_team_projection_summary(team_id: int, opponent_team_id: int, is_home: bool = True, db: Session = Depends(get_db)):
    summary = {}
    for prop_key in NFL_VALID_TEAM_STATS.keys():
        try:
            proj = get_nfl_team_projection(db, team_id, opponent_team_id, prop_key, is_home)
            if hasattr(proj, 'projected_stat'):
                if prop_key == 'MONEYLINE':
                    summary[prop_key] = proj.analysis.winner_name
                else:
                    summary[prop_key] = proj.projected_stat
        except Exception as e:
            print(f"Error getting projection for {prop_key}: {e}")
            continue
    return summary

@app.get("/nfl/projections/summary")
def get_nfl_projection_summary(
    player_id: str = Query(...),
    team_id: int = Query(...),
    opponent_team_id: int = Query(...),
    player_prop_type: str = Query(...),
    team_prop_type: str = Query(...),
    db: Session = Depends(get_db)
):
    player_proj = get_nfl_player_projection(db, player_id, opponent_team_id, player_prop_type)
    team_proj = get_nfl_team_projection(db, team_id, opponent_team_id, team_prop_type)
    return {"player_projection": player_proj, "team_projection": team_proj}

# --- Database Seeding ---
SEED_SECRET = os.getenv("SEED_SECRET", "changeme")
seed_status = {"running": False, "last": None, "error": None}

@app.post("/seed-database")
def seed_database(secret: str, background_tasks: BackgroundTasks):
    if secret != SEED_SECRET:
        raise HTTPException(status_code=403, detail="Invalid seed secret")
    if seed_status["running"]:
        return {"message": "Seeding already in progress"}
    
    def run_seed():
        try:
            seed_status.update({"running": True, "error": None})
            data_seeder.seed_database()
            seed_status.update({"running": False, "last": datetime.utcnow()})
        except Exception as e:
            seed_status.update({"running": False, "error": str(e)})

    background_tasks.add_task(run_seed)
    return {"message": "Seeding started in background"}

@app.get("/seed-status")
def get_seed_status():
    return seed_status

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
