# main.py
# This file is the main entry point for the FastAPI backend server.

import sys
import os
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from typing import List
from datetime import datetime, timedelta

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
from basketball.models import Player, Team, Game, PlayerGameStats
from core.models import User, Bet # Import User and Bet models
from core.projection_engine import get_player_projection
from core.security import verify_password, get_password_hash, create_access_token, SECRET_KEY, ALGORITHM

# Import Pydantic models for request/response validation
from core.schemas import PlayerBase, TeamBase, ProjectionResponse, UserCreate, Token, BetCreate, BetBase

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
    """Creates a new user."""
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
    """Logs in a user and returns a JWT token."""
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

@app.post("/bets", response_model=BetBase, status_code=status.HTTP_201_CREATED)
def track_new_bet(bet: BetCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Saves a new bet to the current user's history."""
    new_bet = Bet(
        user_id=current_user.id,
        sport='BASKETBALL',
        basketball_player_id=bet.basketball_player_id,
        basketball_game_id=bet.basketball_game_id,
        prop_type=bet.prop_type,
        line=bet.line,
        direction=bet.direction,
        odds=bet.odds
    )
    db.add(new_bet)
    db.commit()
    db.refresh(new_bet)
    return new_bet

@app.get("/bets/me", response_model=List[BetBase])
def read_user_bets(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Retrieves all bets for the currently logged-in user with player and team names."""
    # Join with Player and Game tables to get the names
    bets = db.query(Bet).filter(Bet.user_id == current_user.id).options(
        joinedload(Bet.player), 
        joinedload(Bet.game).joinedload(Game.away_team) # Eagerly load related data
    ).all()
    
    # Manually populate the names in the response
    response_bets = []
    for bet in bets:
        # Use .model_dump() for Pydantic v2
        bet_data = BetBase.model_validate(bet)
        if bet.player:
            bet_data.player_name = bet.player.full_name
        if bet.game and bet.game.away_team: # Assuming away_team is the opponent for now
            bet_data.opponent_name = bet.game.away_team.full_name
        response_bets.append(bet_data)
        
    return response_bets


# --- Existing Endpoints ---

@app.get("/players", response_model=List[PlayerBase])
def get_all_players(db: Session = Depends(get_db)):
    five_years_ago = datetime.now().date() - timedelta(days=5*365)
    recent_player_ids_subquery = db.query(PlayerGameStats.player_id).join(Game).filter(Game.game_date >= five_years_ago).distinct()
    players = db.query(Player).filter(Player.id.in_(recent_player_ids_subquery)).all()
    return players

@app.get("/teams", response_model=List[TeamBase])
def get_all_teams(db: Session = Depends(get_db)):
    excluded_abbreviations = ['DRT', 'GNS', 'STP', 'LBN', 'WST', 'EST', 'AND', 'BOM', 'SHE', 'CHS']
    teams = db.query(Team).filter(~Team.abbreviation.in_(excluded_abbreviations)).order_by(Team.full_name).all()
    return teams

@app.post("/projections", response_model=ProjectionResponse)
def create_projection(player_id: int, opponent_team_id: int, prop_type: str, db: Session = Depends(get_db)):
    if not hasattr(PlayerGameStats, prop_type):
        raise HTTPException(status_code=400, detail=f"Invalid prop_type: '{prop_type}'. Must be a valid stat.")
    projection_data = get_player_projection(db, player_id, opponent_team_id, prop_type)
    if "error" in projection_data:
        raise HTTPException(status_code=404, detail=projection_data["error"])
    return projection_data
