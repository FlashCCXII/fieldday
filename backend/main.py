# main.py
# This file is the main entry point for the FastAPI backend server.

import sys
import os
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload
from typing import List
from datetime import datetime, timedelta

from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from fastapi.middleware.cors import CORSMiddleware

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from database.base import Base
from database.db_updater import SessionLocal, engine
from basketball.models import Player, Team, Game, PlayerGameStats
from core.models import User, Bet
from core.projection_engine import get_player_projection
from core.security import verify_password, get_password_hash, create_access_token, SECRET_KEY, ALGORITHM
from core.schemas import PlayerBase, TeamBase, ProjectionResponse, UserCreate, Token, BetCreate, BetOut

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Field Day Sports API",
    description="API for calculating sports betting projections.",
    version="1.0.0"
)

origins = ["http://localhost", "http://localhost:5173"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"], 
    allow_headers=["*"],
)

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

@app.get("/")
def read_root():
    return {"message": "Welcome to the Field Day Sports API"}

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

@app.post("/bets", response_model=BetOut, status_code=status.HTTP_201_CREATED)
def track_new_bet(bet: BetCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Creates a new bet for the logged-in user."""
    db_bet = Bet(
        user_id=current_user.id,
        sport='BASKETBALL',
        basketball_player_id=bet.basketball_player_id,
        basketball_game_id=bet.basketball_game_id,
        prop_type=bet.prop_type,
        line=bet.line,
        direction=bet.direction,
        odds=bet.odds
    )
    db.add(db_bet)
    db.commit()
    db.refresh(db_bet)

    # Eagerly load the relationships to return the names
    player = db.query(Player).filter(Player.id == db_bet.basketball_player_id).first()
    opponent_name = "N/A" # Default opponent name

    return BetOut(
        **db_bet.__dict__,
        player_name=player.full_name if player else "Unknown Player",
        opponent_name=opponent_name 
    )

@app.get("/bets/me", response_model=List[BetOut])
def read_user_bets(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    bets = db.query(Bet).filter(Bet.user_id == current_user.id).options(
        joinedload(Bet.player)
    ).order_by(Bet.created_at.desc()).all()
    
    response_bets = []
    for bet in bets:
        bet_out = BetOut.model_validate(bet)
        if bet.player:
            bet_out.player_name = bet.player.full_name
        # Note: Opponent logic is simplified for now as projections don't require a specific game
        bet_out.opponent_name = "N/A"
        response_bets.append(bet_out)
        
    return response_bets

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
