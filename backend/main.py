# main.py
# This is the final, fully-featured version of the FastAPI server.
# It includes endpoints for player/team projections, user auth, and unified bet tracking.
# This version is updated to pass the new is_home parameter to the projection engines.

import sys
import os
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy import desc, func

# Import security components
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt

# Import the CORS middleware
from fastapi.middleware.cors import CORSMiddleware

# Add the parent directory to the path to allow imports from sibling folders
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import database components and models
from database.base import Base
from database.db_updater import SessionLocal, engine
from basketball.models import Player, Team, Game, PlayerGameStats, TeamGameStats
from core.models import User, Bet
from core.projection_engine import get_player_projection
from core.team_projection_engine import get_team_projection
from core.security import verify_password, get_password_hash, create_access_token, SECRET_KEY, ALGORITHM

# Import Pydantic models for request/response validation
from core.schemas import (
    PlayerBase, TeamBase, PlayerProjectionResponse, TeamProjectionResponse,
    UserCreate, Token, BetCreate, BetOut
)

# Create all database tables (if they don't exist)
Base.metadata.create_all(bind=engine)

# Initialize the FastAPI app
app = FastAPI(
    title="Field Day Sports API",
    description="API for calculating sports betting projections.",
    version="1.0.0"
)

# Add and configure CORS middleware
origins = ["http://localhost", "http://localhost:5173"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Dependency Injection & Security ---
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        raise credentials_exception
    return user

# --- API Endpoints ---

@app.get("/")
def read_root():
    return {"message": "Welcome to the Field Day Sports API"}

# --- User and Authentication Endpoints ---

@app.post("/users/signup", status_code=status.HTTP_201_CREATED)
def create_user(user: UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.email == user.email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    hashed_password = get_password_hash(user.password)
    new_user = User(email=user.email, hashed_password=hashed_password)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"message": f"User {user.email} created successfully."}

@app.post("/token", response_model=Token)
async def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(data={"sub": user.email})
    return {"access_token": access_token, "token_type": "bearer"}

# --- Bet Tracking Endpoints ---

@app.post("/bets", response_model=BetOut)
def track_new_bet(bet: BetCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bet_data = bet.model_dump(by_alias=True, exclude_unset=True)
    new_bet = Bet(**bet_data, user_id=current_user.id, sport="BASKETBALL")
    db.add(new_bet)
    db.commit()
    db.refresh(new_bet)

    bet_response = BetOut.model_validate(new_bet)
    if new_bet.basketball_player_id:
        player = db.query(Player).filter(Player.id == new_bet.basketball_player_id).first()
        bet_response.player_name = player.full_name if player else "Unknown Player"
    if new_bet.basketball_team_id:
        team = db.query(Team).filter(Team.id == new_bet.basketball_team_id).first()
        bet_response.team_name = team.full_name if team else "Unknown Team"
        
    # Add opponent name for context in history
    if new_bet.opponent_team_id:
        opponent = db.query(Team).filter(Team.id == new_bet.opponent_team_id).first()
        bet_response.opponent_name = opponent.full_name if opponent else "Unknown Opponent"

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
        if bet.basketball_team_id:
            team = db.query(Team).filter(Team.id == bet.basketball_team_id).first()
            bet_response.team_name = team.full_name if team else "Unknown Team"
        if bet.opponent_team_id:
            opponent = db.query(Team).filter(Team.id == bet.opponent_team_id).first()
            bet_response.opponent_name = opponent.full_name if opponent else "Unknown Opponent"
        response_bets.append(bet_response)
    return response_bets

# --- Data Endpoints ---

@app.get("/players", response_model=List[PlayerBase])
def get_all_players(db: Session = Depends(get_db)):
    five_years_ago = datetime.now().date() - timedelta(days=5 * 365)
    recent_player_ids = db.query(PlayerGameStats.player_id).join(Game).filter(Game.game_date >= five_years_ago).distinct()
    players = db.query(Player).filter(Player.id.in_(recent_player_ids)).all()
    return players

@app.get("/teams", response_model=List[TeamBase])
def get_all_teams(db: Session = Depends(get_db)):
    CURRENT_TEAMS_ABBREV = [
        'ATL', 'BOS', 'BKN', 'CHA', 'CHI', 'CLE', 'DAL', 'DEN', 'DET', 'GSW',
        'HOU', 'IND', 'LAC', 'LAL', 'MEM', 'MIA', 'MIL', 'MIN', 'NOP', 'NYK',
        'OKC', 'ORL', 'PHI', 'PHX', 'POR', 'SAC', 'SAS', 'TOR', 'UTA', 'WAS'
    ]
    teams = db.query(Team).filter(func.trim(Team.abbreviation).in_(CURRENT_TEAMS_ABBREV)).order_by(Team.full_name).all()
    return teams

# --- Projection Endpoints ---

@app.post("/projections", response_model=PlayerProjectionResponse)
def create_player_projection(player_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    projection_data = get_player_projection(db, player_id, opponent_team_id, prop_type, line, direction, is_home)
    if "error" in projection_data:
        raise HTTPException(status_code=404, detail=projection_data["error"])
    return projection_data

@app.post("/team-projections", response_model=TeamProjectionResponse)
def create_team_projection(team_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    projection_data = get_team_projection(db, team_id, opponent_team_id, prop_type, line, direction, is_home)
    if "error" in projection_data:
        raise HTTPException(status_code=404, detail=projection_data["error"])
    return projection_data

