# main.py
# Fully updated FastAPI server with basketball & football support

import os
# Before anything imports numpy (see the Dockerfile): one BLAS thread, so
# OpenBLAS doesn't allocate per-core buffers for every core on the host.
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import json
import uuid
from pydantic import BaseModel, Field
import sys
from fastapi import FastAPI, Depends, HTTPException, status, Query, Header, Request, Response
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import asc, desc, func, or_, text
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

# Built frontend, copied here by the Docker build (see Dockerfile). Absent in
# local dev, where Vite serves the frontend on its own port instead.
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

# Path for sibling folder imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Database
from database.base import Base
from database.db_updater import SessionLocal, engine
from database.schema_migrations import run_migrations

# Models
from basketball.models import Player, Team, Game, PlayerGameStats, TeamGameStats
from basketball.projection_engine import get_player_projection, VALID_STATS as PLAYER_VALID_STATS
from basketball.team_projection_engine import get_team_projection, VALID_STATS as TEAM_VALID_STATS
import football.roster as nfl_roster_rules
from core import clock, records, slips, social
from basketball.projection_engine import COMPOSITE_STATS as NBA_COMPOSITE_STATS
from sqlalchemy.orm import object_session
from football.models import NFLDepthOverride, NFLGame, NFLInjury, NFLPlayer, NFLPlayerGameStats, NFLTeam
from football.projection_engine import (
    get_nfl_player_projection,
    nfl_props_for_position,
    NFL_POSITION_GROUP,
    NFL_VALID_PLAYER_STATS as NFL_VALID_PLAYER_STATS,
    NFL_RATE_STATS as NFL_RATE_STATS,
    NFL_DERIVED_STATS as NFL_DERIVED_STATS,
    NFL_ANYTIME_TD as NFL_ANYTIME_TD,
)
from football.team_projection_engine import get_nfl_team_projection, get_nfl_team_projection_points_only, NFL_VALID_TEAM_STATS as NFL_VALID_TEAM_STATS
from core.models import User, Bet, BetStatus, Follow, SeedRun, Sport
from core.firebase_auth import FirebaseAuthService
from core.bet_resolution import (
    CURRENT_LINE_BASIS,
    apply_verdict,
    auto_resolvable,
    resolve_bet,
)
from core.projection_math import hit_probability
from core import account, age, branding, experience, user_settings, leagues, sport_registry, top_picks
from availability import status as avail_status
from core.model_version import model_version
from core.bet_linking import link_after_the_fact, link_at_placement

# Schemas
from core.schemas import (
    TeamBrand,
    BetBatchCreate, BetCreate, BetOut, BetResolveResult, BetStatusUpdate, SlipOut,
    Likelihood, MatchupOut, MatchupRoster, RosterPlayer, TopPick,
)
from basketball.schemas import (
    NBAPlayerBase, NBATeamBase, NBAPlayerProjectionResponse, NBATeamProjectionResponse,
    NBAPlayerProjectionSummary, NBATeamProjectionSummary
)
from football.schemas import (
    NFLPlayerBase, NFLTeamBase, NFLPlayerProjectionResponse, NFLTeamProjectionResponse, NFLPlayerProjectionSummary, NFLTeamProjectionSummary
)

# Error reporting: Sentry when SENTRY_DSN is set (before the app, so it hooks FastAPI).
from core import monitoring  # noqa: E402
monitoring.init()

# Naming: in this codebase "bet" (tables, fields, /bets endpoints) means a
# saved PICK. The product says picks (item 23a); user-facing strings must too.

# FastAPI app
# The interactive API docs map every endpoint for anyone who asks; production serves none of them
# (Dec 2026 audit). On locally; API_DOCS=1 turns them on anywhere, API_DOCS=0 off.
API_DOCS = (os.getenv("API_DOCS") or ("0" if os.getenv("RENDER") else "1")).strip() == "1"

app = FastAPI(
    title="Field Day Plays API",
    description="API for calculating sports betting projections.",
    version="1.0.0",
    docs_url="/docs" if API_DOCS else None,
    redoc_url="/redoc" if API_DOCS else None,
    openapi_url="/openapi.json" if API_DOCS else None,
)

# CORS
#
# Production is SAME-ORIGIN: the Docker image serves the built frontend from
# this app (see Dockerfile), so no browser origin needs to be allowed there.
# These entries are for local development, where Vite serves the UI on :5173.
#
# Removed (Sept 2026 audit, 3.9): the old Vercel deployment's origin, which no
# longer exists, and a regex admitting ANY *.vercel.app site - a site anyone
# can deploy - with credentials allowed.
origins = [
    "http://localhost",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# The old onrender.com address 301s to the custom domain once CANONICAL_HOST is set.
from core import canonical_host  # noqa: E402
canonical_host.install(app)

# Body-size cap, per-IP rate limits and browser security headers (CSP, HSTS,
# nosniff, no framing). Added last, so it runs first. See core/security.py.
from core import security  # noqa: E402
security.install(app, os.path.join(FRONTEND_DIST, "index.html") if FRONTEND_DIST else None)

# --- League-generic game lines (CFB; later EPL/UCL, MLB game lines) ---------
# Routes under /leagues/{league}/..., served only for live (or previewed)
# leagues stored in the generic tables. Registered here, well before the SPA
# catch-all at the bottom of this file.
from gamelines import bets as gl_bets, engine as gl_engine, routes as gl_routes  # noqa: E402
from gamelines.models import LeagueGame, LeaguePlayer, LeaguePlayerGameStat, LeagueTeam  # noqa: E402,F401  (create_all)
from odds.models import PropLine  # noqa: E402,F401  (create_all)
from odds import lookup as odds_lookup  # noqa: E402
from gamelines import board as slate_board  # noqa: E402
from core.models import sync_generic_refs  # noqa: E402
from core.schemas import MarketLine  # noqa: E402

app.include_router(gl_routes.router)
from history import routes as history_routes  # noqa: E402
from history.models import ProjectionSnapshot  # noqa: E402,F401  (create_all)
app.include_router(history_routes.router)
gl_bets.register()

# --- Startup Event ---
@app.on_event("startup")
async def startup_event():
    """Create database tables on startup."""
    try:
        Base.metadata.create_all(bind=engine)
        print("✅ Database tables created/verified successfully")
    except Exception as e:
        print(f"⚠️  Warning: Could not connect to database on startup: {e}")
        print("⚠️  Tables will be created on first database access")
        return

    # create_all() only creates missing TABLES - it never alters an existing
    # one, so new columns on an existing model need explicit DDL.
    run_migrations(engine)

    # Injury statuses every few minutes on game days (item 27a). On by default
    # on Render; AVAILABILITY_POLL=0 turns it off.
    from availability import poller
    poller.start()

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
    
    token = authorization.split(" ", 1)[1]

    # Verification is fully in core/firebase_auth.py, which raises 401 for any
    # token it cannot prove genuine and 503 if Google's certs are unreachable.
    # HTTPExceptions pass straight through; anything else is a bug, and it
    # fails CLOSED as a 401 rather than leaking the exception text.
    #
    # No per-request logging of the decoded user. The previous version printed
    # every caller's email and claims to the Render logs on every request.
    try:
        user_data = FirebaseAuthService.get_user_from_token(token)
        return FirebaseAuthService.create_or_get_user(user_data, db)
    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Authentication error ({type(e).__name__})")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed",
            headers={"WWW-Authenticate": "Bearer"},
        )

# The HTML shell names the current build's files, so it's checked every time (a deploy shows at once).
SHELL_HEADERS = {"Cache-Control": "no-cache"}

# The app's top-level routes (frontend/src/App.jsx). Any other path is the client's "send it home".
APP_ROUTES = {"players", "teams", "discover", "hot-cold", "about", "terms", "privacy", "responsible-gaming", "play-of-the-day",
              "playbook", "games", "matchups", "picks", "projections", "past-weeks", "my-picks", "community", "u",
              "settings"}
_SHELL: dict = {}


def shell_html(path: str) -> HTMLResponse:
    """
    index.html with this route's own canonical link. The static one named the home page on
    every route (Dec 2026), which tells search engines every page is a copy of home. Unknown
    paths keep the home page's.
    """
    import html as _html
    import re as _re
    from core import canonical_host as _ch
    if "html" not in _SHELL:
        with open(os.path.join(FRONTEND_DIST, "index.html"), encoding="utf-8") as fh:
            _SHELL["html"] = fh.read()
    parts = [p for p in (path or "").split("/") if p]
    own = parts and parts[0] in APP_ROUTES
    url = f"https://{_ch.canonical_host() or 'www.fielddayplays.com'}/{'/'.join(parts) if own else ''}"
    page = _re.sub(r'<link rel="canonical" href="[^"]*"\s*/?>',
                   f'<link rel="canonical" href="{_html.escape(url, quote=True)}" />', _SHELL["html"], count=1)
    return HTMLResponse(page, headers=SHELL_HEADERS)


def looks_like_a_file(path: str) -> bool:
    """/wp-admin/install.php, /robots.txt: a file that isn't there is a 404, not the app (no route has a dot)."""
    import re as _re
    return bool(_re.search(r"\.[A-Za-z0-9]{1,8}$", path or ""))


# --- Root ---
@app.get("/")
def read_root():
    # In the single-service deployment the built frontend is served here
    # instead; this JSON response is the API-only fallback for local dev.
    if FRONTEND_DIST and os.path.isfile(os.path.join(FRONTEND_DIST, "index.html")):
        return shell_html("")
    return {"message": "Welcome to the Field Day Plays API"}

# --- Health Check (used by Render, see DEPLOYMENT.md) ---
# 503 when the database is unreachable, so the uptime monitor (and Render)
# see an outage instead of a 200 that says "error" in its body. The
# exception's text isn't echoed: it can carry the connection host.
from core import heavy as _heavy  # noqa: E402
from core import line_gap  # noqa: E402


@app.exception_handler(_heavy.Busy)
async def _busy_handler(request, exc):
    # A heavy computation queued longer than core/heavy.WAIT_SECONDS: say so,
    # rather than a 500. The frontend retries on its next load.
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": "Busy right now, try again in a moment."}, status_code=503)


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    from fastapi.responses import JSONResponse
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:  # noqa: BLE001
        print(f"⚠️  health: database unreachable: {type(e).__name__}")
        return JSONResponse({"status": "error", "database": "unreachable"}, status_code=503)
    return {"status": "ok", "database": "ok"}

# /debug/auth was removed (Sept 2026 audit, 0.1). It exposed the token
# verification path - including the unsigned-decode fallback - to the public
# internet and echoed decoded claims back to the caller.

# --- Bet Tracking ---

def serialize_bet(db: Session, bet: Bet) -> BetOut:
    """
    Attach display names to a bet, resolving every id against the table that
    belongs to THIS BET'S SPORT.

    The previous version looked names up by trying basketball_teams first and
    only falling through to nfl_teams when that came back empty. Because NBA
    team ids (1-30) and NFL team ids (1-32) occupy the same range, the NBA
    lookup nearly always succeeded - so NFL bets were labelled with NBA teams.
    `bet.sport` is non-null on every row, so there is never a reason to guess.
    """
    out = BetOut.model_validate(bet)
    # Keyed on LEAGUE, never on sport with an `else` - a CFB bet is sport
    # FOOTBALL and would otherwise have been named from the NFL tables.
    league_id = leagues.league_id_for_bet(bet)
    out.league = league_id

    if league_id == "nba":
        player_id, team_id, game_id = (
            bet.basketball_player_id, bet.basketball_team_id, bet.basketball_game_id
        )
    elif league_id == "nfl":
        player_id, team_id, game_id = (
            bet.nfl_player_id, bet.nfl_team_id, bet.nfl_game_id
        )
    else:
        player_id = bet.subject_ref if bet.subject_kind == "player" else None
        team_id = bet.subject_ref if bet.subject_kind == "team" else None
        game_id = bet.game_ref

    if league_id in leagues.LEAGUES and leagues.get(league_id).storage == "gamelines":
        # League-generic tables: ids are league_teams / league_games ids.
        ids = [int(x) for x in (team_id, bet.opponent_team_id) if x is not None]
        names = dict(db.query(LeagueTeam.id, LeagueTeam.name).filter(LeagueTeam.id.in_(ids)).all())
        if team_id is not None:
            out.team_name = names.get(int(team_id)) or "Unknown team"
        if bet.opponent_team_id is not None:
            out.opponent_name = names.get(int(bet.opponent_team_id)) or "Unknown opponent"
        if player_id is not None:
            lp = db.query(LeaguePlayer).filter(LeaguePlayer.id == int(player_id)).first()
            out.player_name = lp.name if lp else "Unknown player"
            if lp is not None and lp.team_id is not None and not out.team_name:
                out.team_name = db.query(LeagueTeam.name).filter(LeagueTeam.id == lp.team_id).scalar()
        if game_id is not None:
            g = db.query(LeagueGame).filter(LeagueGame.id == int(game_id)).first()
            if g is not None:
                out.game_date = g.game_date

    has_tables = league_id in sport_registry.LEAGUE_TABLES
    if has_tables:
        if player_id is not None:
            out.player_name = sport_registry.player_name(db, league_id, player_id) or "Unknown player"
        if team_id is not None:
            out.team_name = sport_registry.team_name(db, league_id, team_id) or "Unknown team"
        if bet.opponent_team_id is not None:
            out.opponent_name = (
                sport_registry.team_name(db, league_id, bet.opponent_team_id) or "Unknown opponent"
            )
        if game_id is not None:
            tables = sport_registry.tables_for(league_id)
            game = db.query(tables.game_model).filter(tables.game_model.id == game_id).first()
            if game is not None:
                out.game_date = game.game_date

    out.auto_resolvable = auto_resolvable(bet, has_game=game_id is not None)
    _attach_imagery(db, bet, out)
    # Slip health (item 27d): a saved pick whose player is now out or uncertain
    # says so right away. Pending picks only - a settled one is history.
    if bet.status == BetStatus.PENDING and player_id is not None:
        st = avail_status.current(db, league_id, [player_id]).get(str(player_id))
        out.player_status = st["label"] if st else None
    return out


def _attach_imagery(db: Session, bet: Bet, out: BetOut) -> None:
    """
    Headshot and team colours for the bet's subject, via core/branding.py (so
    the same on/off policy as everywhere else applies). Best effort: history
    must render even if a player has since left the reference tables.
    """
    try:
        league_id = leagues.league_id_for_bet(bet)
        if league_id == "nfl":
            if bet.nfl_player_id:
                player = db.query(NFLPlayer).filter(NFLPlayer.id == bet.nfl_player_id).first()
                out.headshot_url = branding.nfl_headshot(player)
                abbr = getattr(player, "team_abbr", None)
                team = db.query(NFLTeam).filter(NFLTeam.team_abbr == abbr).first() if abbr else None
            else:
                team = db.query(NFLTeam).filter(NFLTeam.id == bet.nfl_team_id).first()
            out.team_brand = TeamBrand(**branding.nfl_team_brand(team)) if team else None
        elif league_id == "nba":
            team_id = bet.basketball_team_id
            if bet.basketball_player_id:
                out.headshot_url = branding.nba_headshot(bet.basketball_player_id)
                from basketball.rosters import current_team
                team_id = current_team(db, bet.basketball_player_id)
            team = db.query(Team).filter(Team.id == team_id).first() if team_id else None
            out.team_brand = TeamBrand(**branding.nba_team_brand(team)) if team else None
    except Exception as exc:  # noqa: BLE001 - imagery must never break history
        print(f"⚠️  imagery skipped for bet {bet.id}: {type(exc).__name__}")


def _validate_bet_payload(bet: BetCreate) -> None:
    """
    Reject payloads whose sport and id fields disagree before they reach the
    database, where the mismatch would be silent and only show up as a wrong
    name on the history screen.
    """
    nba_ids = (bet.basketball_player_id, bet.basketball_team_id, bet.basketball_game_id)
    nfl_ids = (bet.nfl_player_id, bet.nfl_team_id, bet.nfl_game_id)

    # League: must be one we actually serve, and agree with the legacy sport.
    legacy_league = leagues.LEGACY_SPORT_TO_LEAGUE.get(bet.sport)
    if bet.league is not None:
        if not leagues.is_live(bet.league):
            raise HTTPException(400, f"Picks on '{bet.league}' aren't supported yet.")
        if bet.league in ("nfl", "nba") and bet.league != legacy_league:
            raise HTTPException(400, f"League '{bet.league}' doesn't match sport {bet.sport.value}.")
    league_id = bet.league or legacy_league
    if league_id not in ("nfl", "nba"):
        # Newer leagues carry only generic refs; nothing below applies to them.
        if not bet.subject_ref or bet.subject_kind not in ("player", "team"):
            raise HTTPException(400, "A pick must name a player or a team.")
        lg = leagues.get(league_id)
        if bet.subject_kind == "player" and not lg.has_player_markets:
            raise HTTPException(400, f"{lg.name} has team markets only.")
        if any(v is not None for v in nba_ids + nfl_ids):
            raise HTTPException(400, f"A {lg.name} pick can't carry NFL/NBA ids.")
        return

    if bet.sport == Sport.BASKETBALL and any(v is not None for v in nfl_ids):
        raise HTTPException(400, "A basketball pick can't carry NFL ids.")
    if bet.sport == Sport.FOOTBALL and any(v is not None for v in nba_ids):
        raise HTTPException(400, "A football pick can't carry NBA ids.")

    subject = (
        (bet.basketball_player_id, bet.basketball_team_id)
        if bet.sport == Sport.BASKETBALL
        else (bet.nfl_player_id, bet.nfl_team_id)
    )
    if all(v is None for v in subject):
        raise HTTPException(400, "A pick must name either a player or a team.")


def _build_bet(bet: BetCreate, user_id: int) -> Bet:
    """
    Construct a Bet, stamping the convention its line was entered in.

    `line_basis` is set here rather than accepted from the client because it
    describes what the *server* showed when the number was typed. A client
    could otherwise claim a basis its projection never used, and the resolver
    trusts this field to decide a spread's sign.
    """
    return Bet(
        **bet.model_dump(exclude_unset=True, exclude=_SERVER_OWNED_BET_FIELDS),
        user_id=user_id,
        line_basis=CURRENT_LINE_BASIS,
    )


# Fields only the server may set. A client could otherwise post a flattering
# `model_p_hit` and have it stored as the model's view.
_SERVER_OWNED_BET_FIELDS = {
    "line_basis", "game_link_source", "model_projection", "model_sd", "model_p_hit",
    "model_recent_avg", "model_version",
}


def _snapshot_model(db: Session, bet: Bet) -> None:
    """
    Stamp what the model says about this bet, at its line and side, right now.

    Best effort by design: a projection failure (no history, a market the
    engine can't price) leaves the snapshot empty and the bet is still saved.
    Blocking someone's bet because the model had nothing to say would be
    backwards.
    """
    try:
        line, direction = bet.line, getattr(bet.direction, "value", bet.direction)
        league = leagues.league_id_for_bet(bet)
        if league == "nfl":
            if bet.nfl_player_id:
                proj = get_nfl_player_projection(
                    db, str(bet.nfl_player_id), bet.opponent_team_id, bet.prop_type,
                    bool(bet.is_home), line, direction)
            elif bet.nfl_team_id:
                proj = get_nfl_team_projection(
                    db, bet.nfl_team_id, bet.opponent_team_id, bet.prop_type,
                    bool(bet.is_home), line, direction)
            else:
                return
        elif league == "nba":
            if bet.basketball_player_id:
                proj = get_player_projection(
                    db, bet.basketball_player_id, bet.opponent_team_id, bet.prop_type,
                    bool(bet.is_home), line, direction)
            elif bet.basketball_team_id:
                proj = get_team_projection(
                    db, bet.basketball_team_id, bet.opponent_team_id, bet.prop_type,
                    bool(bet.is_home), line, direction)
            else:
                return
        elif league in leagues.LEAGUES and leagues.get(league).storage == "gamelines":
            if not (bet.game_ref and bet.subject_kind in ("team", "player") and bet.subject_ref):
                return
            game = db.query(LeagueGame).filter(LeagueGame.id == int(bet.game_ref)).first()
            if game is None:
                return
            if bet.subject_kind == "player":
                from gamelines import props as gl_props
                proj = gl_props.price(db, league, int(bet.subject_ref), bet.prop_type,
                                      bet.opponent_team_id, line, direction)
            else:
                proj = gl_engine.price(db, league, game, int(bet.subject_ref), bet.prop_type, line, direction)
            if proj is None:
                return
        else:
            # No engine registered for this league's snapshot yet.
            return

        projected = projection_field(proj, "projected_stat")
        upper = projection_field(proj, "upper_bound")
        pct = projection_field(proj, "likelihood", "percentage")
        if projected is None:
            return
        bet.model_projection = float(projected)
        bet.model_sd = float(upper - projected) if upper is not None else None
        bet.model_p_hit = float(pct) if pct is not None else None
        recent = projection_field(proj, "analysis", "recent_avg")
        bet.model_recent_avg = float(recent) if isinstance(recent, (int, float)) else None
        bet.model_version = model_version(league)
    except Exception as exc:  # noqa: BLE001 - never block the bet
        print(f"⚠️  model snapshot skipped for {bet.prop_type}: {type(exc).__name__}: {exc}")


def _snapshot_market_line(db: Session, bet: Bet) -> None:
    """The posted line when the bet was tracked (odds/), preferred book first."""
    try:
        sync_generic_refs(bet)      # league/subject_* are otherwise set at flush
        if bet.subject_kind == "player" and bet.subject_ref and bet.league:
            posted = odds_lookup.lines_for(db, bet.league, bet.subject_ref, bet.prop_type)
            if posted:
                bet.market_line, bet.market_book = posted[0]["line"], posted[0]["book"]
    except Exception as exc:  # noqa: BLE001 - never block the bet
        print(f"⚠️  market line snapshot skipped: {type(exc).__name__}: {exc}")


@app.post("/bets", response_model=BetOut)
def track_new_bet(bet: BetCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    age.require(current_user)
    _validate_bet_payload(bet)
    new_bet = _build_bet(bet, current_user.id)
    # A single is a one-leg slip; giving it an id keeps "no slip_id" meaning
    # exactly "tracked before slips existed" (database/cleanup_legacy_bets.py).
    new_bet.slip_id = uuid.uuid4().hex
    link_at_placement(db, new_bet, datetime.utcnow())
    _snapshot_model(db, new_bet)
    _snapshot_market_line(db, new_bet)
    db.add(new_bet)
    db.commit()
    db.refresh(new_bet)
    return serialize_bet(db, new_bet)


@app.post("/bets/batch", response_model=List[BetOut])
def track_bets_batch(
    payload: BetBatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Track several props from one matchup in a single request.

    All-or-nothing on purpose: the user ticked these boxes as one slip, so a
    partial write would leave them unsure which half landed.
    """
    age.require(current_user)
    for bet in payload.bets:
        _validate_bet_payload(bet)

    created = [_build_bet(bet, current_user.id) for bet in payload.bets]
    # One slip, one id, written with the legs (core/slips.py). Stored, so the
    # history never has to guess which bets went together.
    slip_id = uuid.uuid4().hex
    for new_bet in created:
        new_bet.slip_id = slip_id
    now = datetime.utcnow()
    for new_bet in created:
        # A bet with no game can't settle itself. Screens that know the game
        # send it; for the rest (the Projections page), match the next
        # unplayed meeting of the two sides. See core/bet_linking.py.
        link_at_placement(db, new_bet, now)
        _snapshot_model(db, new_bet)
        _snapshot_market_line(db, new_bet)
    db.add_all(created)
    db.commit()
    for bet in created:
        db.refresh(bet)
    return [serialize_bet(db, bet) for bet in created]


@app.get("/bets/me", response_model=List[BetOut])
def read_user_bets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    bet_status: Optional[BetStatus] = Query(None, alias="status"),
):
    query = db.query(Bet).filter(Bet.user_id == current_user.id, Bet.deleted_at.is_(None))
    if bet_status is not None:
        query = query.filter(Bet.status == bet_status)
    bets = query.order_by(desc(Bet.created_at)).all()
    return [serialize_bet(db, bet) for bet in bets]


@app.get("/bets/me/slips", response_model=List[SlipOut])
def read_user_slips(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    The user's bets grouped by the slip they were placed on, newest first,
    each with its slip-level result. Singles (and pre-slip bets) come back as
    one-leg slips with slip_id None. Rule: core/slips.py.
    """
    bets = (db.query(Bet).filter(Bet.user_id == current_user.id, Bet.deleted_at.is_(None))
            .order_by(desc(Bet.created_at), desc(Bet.id)).all())
    out = []
    for g in slips.group(bets):
        out.append(SlipOut(**{**g, "bets": [serialize_bet(db, b) for b in g["bets"]]}))
    return out


@app.post("/bets/resolve", response_model=BetResolveResult)
def resolve_pending_bets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Settle every pending bet whose game has finished.

    Safe to call repeatedly: bets whose game hasn't finished, or whose market
    can't be settled automatically, are simply left alone.
    """
    pending = (
        db.query(Bet)
        .filter(Bet.user_id == current_user.id, Bet.status == BetStatus.PENDING)
        .all()
    )

    changed = []
    for bet in pending:
        # Bets tracked before placement-time linking have no game; match them
        # from the day they were placed so they can settle too.
        linked = link_after_the_fact(db, bet)
        if apply_verdict(bet, resolve_bet(db, bet)) or linked:
            changed.append(bet)

    if changed:
        db.commit()
        for bet in changed:
            db.refresh(bet)

    # Deleted bets are still settled (above) - a deleted loss mustn't escape
    # the public record - but they're not reported back to the owner.
    visible = [b for b in changed if b.deleted_at is None]
    return BetResolveResult(
        checked=len([b for b in pending if b.deleted_at is None]),
        settled=len(visible),
        bets=[serialize_bet(db, bet) for bet in visible],
    )


@app.patch("/bets/{bet_id}", response_model=BetOut)
def update_bet_status(
    bet_id: int,
    update: BetStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Manual override, for what auto-resolution can't reach: postponed games,
    stat corrections, markets with no unambiguous settlement rule, and bets
    tracked before games were linked.
    """
    bet = db.query(Bet).filter(Bet.id == bet_id, Bet.user_id == current_user.id).first()
    if bet is None:
        # Scoped to the current user, so a bet belonging to someone else is
        # reported as missing rather than forbidden - no existence leak.
        raise HTTPException(404, "Pick not found.")

    bet.status = update.status
    if update.actual_value is not None:
        bet.actual_value = update.actual_value
    # Recording the source means a later auto-resolution pass can see the user
    # already decided this one. (Auto-resolution only looks at PENDING bets, so
    # in practice a manual verdict is never overwritten.)
    bet.settled_by = "manual"
    bet.settled_at = func.now() if update.status != BetStatus.PENDING else None
    if update.status == BetStatus.PENDING:
        bet.settled_by = None

    db.commit()
    db.refresh(bet)
    return serialize_bet(db, bet)


@app.delete("/bets/{bet_id}")
def delete_bet(
    bet_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    bet = db.query(Bet).filter(Bet.id == bet_id, Bet.user_id == current_user.id,
                               Bet.deleted_at.is_(None)).first()
    if bet is None:
        raise HTTPException(404, "Pick not found.")
    # Soft delete (core/models.Bet.deleted_at): undoable, and not a way to
    # wipe a loss off a public record.
    bet.deleted_at = func.now()
    db.commit()
    return {"deleted": [bet_id]}


@app.delete("/bets/slips/{slip_id}")
def delete_slip(
    slip_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Soft-delete every leg of one of the user's slips."""
    legs = db.query(Bet).filter(Bet.slip_id == slip_id, Bet.user_id == current_user.id,
                                Bet.deleted_at.is_(None)).all()
    if not legs:
        raise HTTPException(404, "Slip not found.")
    for b in legs:
        b.deleted_at = func.now()
    db.commit()
    return {"deleted": [b.id for b in legs]}


class _RestoreRequest(BaseModel):
    ids: List[int] = Field(..., max_length=200)


@app.post("/bets/restore")
def restore_bets(
    body: _RestoreRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Undo a delete."""
    legs = db.query(Bet).filter(Bet.id.in_(body.ids), Bet.user_id == current_user.id,
                                Bet.deleted_at.isnot(None)).all()
    for b in legs:
        b.deleted_at = None
    db.commit()
    return {"restored": [b.id for b in legs]}

def _browser_page(request: Request):
    """/players and /teams are BOTH an API path (NBA lists) and an app page
    (the Players / Teams tabs). A browser loading the page asks for HTML; the
    API client asks for JSON - so a refresh on /players gets the app."""
    accept = request.headers.get("accept", "")
    index = os.path.join(FRONTEND_DIST, "index.html") if FRONTEND_DIST else None
    if "text/html" in accept and index and os.path.isfile(index):
        return FileResponse(index)
    return None


# --- Basketball Data ---
@app.get("/players", response_model=List[NBAPlayerBase])
def get_all_players(request: Request, db: Session = Depends(get_db)):
    page = _browser_page(request)
    if page is not None:
        return page
    five_years_ago = datetime.now().date() - timedelta(days=5*365)
    recent_player_ids = db.query(PlayerGameStats.player_id).join(Game).filter(Game.game_date >= five_years_ago).distinct()
    players = db.query(Player).filter(Player.id.in_(recent_player_ids)).all()
    return players

@app.get("/teams", response_model=List[NBATeamBase])
def get_all_teams(request: Request, db: Session = Depends(get_db)):
    page = _browser_page(request)
    if page is not None:
        return page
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
    # The positions with player props (NFL_PROP_POSITIONS, below). The projection page's picker was
    # sent every player we hold (6,528 - linemen, defensive backs - 540 KB) and kept these (Dec 2026).
    return db.query(NFLPlayer).filter(NFLPlayer.position.in_(NFL_PROP_POSITIONS)).all()

@app.get("/nfl/teams", response_model=List[NFLTeamBase])
def get_all_nfl_teams(db: Session = Depends(get_db)):
    return db.query(NFLTeam).all()

# --- Schedule & matchups ---------------------------------------------------
#
# These back the matchup-first selection flow: pick a game, then pick players
# and markets from the two rosters, instead of typing a player name and a team
# name separately for every single prop.

# Positions worth offering props on. Nobody bets an individual lineman, and
# including them buries the eight players a user actually wants behind fifty
# they don't.
NFL_PROP_POSITIONS = ("QB", "RB", "FB", "WR", "TE", "K")

# How far back to look when building an NBA roster. basketball_players has no
# team column - the only record of who plays where is the box scores - so the
# roster is "players who appeared for this team recently". Three weeks is long
# enough to include rotation players who've had a night off and short enough to
# drop anyone traded away.
NBA_ROSTER_LOOKBACK_DAYS = 21

# NBA markets in the order the DFS apps list them: the headline stats and
# combos first, then shooting and the rest.
_NBA_FIRST = ("pts", "reb", "ast", "pra", "fantasy", "3pm", "pr", "pa", "ra", "stl", "blk", "stocks", "tov")
NBA_PROP_ORDER = [k.upper() for k in _NBA_FIRST] + [
    k.upper() for k in [*PLAYER_VALID_STATS, *NBA_COMPOSITE_STATS] if k not in _NBA_FIRST]

# --- Trimming the roster to the players anyone actually bets on -------------
#
# The full roster is noisy: five receivers who play special teams, a third
# quarterback, practice-squad call-ups. Testers reported it as clutter, and
# they're right - the useful list is the players who take the field.
#
# Depth is MEASURED, not declared. The nflverse depth-chart feed was evaluated
# for this (see analysis/check_depth_charts.py) and rejected: it has zero rows
# for 2025 and 2026. Snap counts say the same thing better anyway - a listed
# WR3 routinely out-snaps the listed WR2.
#
# How many of each position group are shown by default. WR gets four because
# three- and four-receiver sets are standard; QB2 is included because a backup
# who starts is exactly the case someone goes looking for.
NFL_PRIMARY_DEPTH = {"QB": 2, "RB": 3, "WR": 4, "TE": 3, "K": 1}
# Display order, so the trimmed list reads like a depth chart.
NFL_GROUP_ORDER = ["QB", "RB", "WR", "TE", "K"]

# Groups where the "must have recorded usage to be primary" rule doesn't apply.
# Kickers take no OFFENSIVE snaps, so offense_snaps is null or zero for every
# one of them - the usage test would hide the entire position. There is only
# ever one kicker, so rank 1 is the starter by definition.
NFL_USAGE_EXEMPT_GROUPS = {"K"}

# basketball_players has no position column, so there are no groups to rank
# within - a rotation is about nine deep, and the top eight by minutes is the
# set worth showing.
NBA_PRIMARY_COUNT = 8

# How many of the team's recent games define current usage. Deliberately a
# count of GAMES rather than a date window: early in a season a date window
# finds nothing, and the sensible fallback is the tail of last season rather
# than an empty list.
USAGE_GAMES = 8


def _rank_by_usage(players, usage_by_id, group_of, primary_limit, usage_exempt=()):
    """
    Attach usage, position group, depth rank and the is_primary flag.

    `primary_limit` is a callable taking a group name and returning how many of
    that group are shown by default; `group_of` maps a player to their group.

    Players with no usage recorded sort last and are never primary. That is
    deliberate: an unknown is not a starter, and putting them at the top of the
    default view is exactly the clutter this removes.
    """
    for p in players:
        stats = usage_by_id.get(str(p.id))
        p.usage = round(stats[0], 1) if stats else None
        p.usage_games = stats[1] if stats else 0
        # Which team those appearances were with. Differs from the player's
        # current team exactly when he has moved and not yet played, which is
        # the case the UI needs to explain rather than show as a bare number.
        p.usage_team = stats[2] if stats else None
        p.position_group = group_of(p)

    by_group = {}
    for p in players:
        by_group.setdefault(p.position_group, []).append(p)

    ranked = []
    for group, members in by_group.items():
        # Sort unknown usage to the bottom without letting None compare. The
        # ranking key is `rank_score` where the usage source supplies one
        # (NFL: position-specific, current-team-first - _nfl_usage), else usage.
        def score(p):
            st = usage_by_id.get(str(p.id))
            return st[3] if st and len(st) > 3 else p.usage
        members.sort(key=lambda p: (score(p) is None, -(score(p) or 0), p.name))
        limit = primary_limit(group)
        exempt = group in usage_exempt
        if exempt:
            # Offensive snaps are a real number for a kicker and always zero,
            # which is worse than no number: "0.0 snaps/game" reads as "doesn't
            # play". Drop it rather than report a figure that measures the
            # wrong thing. usage_games is left alone so the UI can still tell
            # "played, workload not tracked" from "never appeared".
            for p in members:
                p.usage = None
        for i, p in enumerate(members, start=1):
            p.depth_rank = i
            p.is_primary = i <= limit and (exempt or (p.usage is not None and p.usage > 0))
        ranked.extend(members)

    return ranked


# How far back to look for a player's appearances. A season plus an offseason,
# so a player who moved in the summer still has last season's workload on file.
USAGE_LOOKBACK_DAYS = 400


def _summarise_usage(rows, games):
    """
    Fold (player_id, usage, team, date) rows, newest first, into per-player
    averages over each player's OWN most recent `games` appearances.

    Done in Python rather than SQL because "the last N rows per player" needs a
    window function, and the row count here is a roster's worth of one season.
    """
    per_player = {}
    for pid, value, team, _date in rows:
        bucket = per_player.setdefault(str(pid), {"values": [], "team": team})
        if len(bucket["values"]) < games:
            bucket["values"].append(float(value or 0))

    return {
        pid: (sum(b["values"]) / len(b["values"]), len(b["values"]), b["team"])
        for pid, b in per_player.items()
        if b["values"]
    }


# Who starts: current-team, current-season usage first; a player who hasn't
# played for his current team this season (a new signing, a starter back
# from injury) falls back to his own last appearances, discounted - real
# evidence, but not evidence about THIS role. Ranked on a position-specific
# measure, because snaps alone can't tell a starting QB from a backup who
# took the field for a handful of plays: pass attempts for QBs, carries +
# targets for backs, snaps for receivers and tight ends.
#
# Reported Oct 2026: Brady Cook listed as the Dolphins' QB1 off his Jets
# snaps, over Malik Willis, who was starting for Miami.
USAGE_CURRENT_GAMES = 4          # recent current-team games that define the role
PRIOR_TEAM_DISCOUNT = 0.75       # weight on usage earned elsewhere / last season


def _usage_score(position, row):
    pos = (position or "").upper()
    if pos == "QB":
        return float(row.pass_attempts or 0)
    if pos in ("RB", "FB"):
        return float((row.rushing_attempts or 0) + (row.targets or 0))
    return float(row.offense_snaps or 0)


def _nfl_usage(db: Session, player_ids, before_date, team_abbr=None, season=None, positions=None):
    """
    {player_id: (snaps/game, games, team, rank_score)}.

    rank_score is what the roster orders by (see the note above): the mean
    position-specific usage over the player's last USAGE_CURRENT_GAMES games
    for `team_abbr` in `season`; failing that, over his own last USAGE_GAMES
    appearances anywhere, times PRIOR_TEAM_DISCOUNT. snaps/game stays the
    displayed figure and what the Top Picks role filter reads.

    Kenneth Walker (moved SEA -> KC, no KC games yet) still ranks off his
    Seattle workload - that was the reason for reading prior appearances at
    all - but no longer outranks a player starting for the team right now.
    """
    if not player_ids:
        return {}
    positions = positions or {}
    q = (
        db.query(NFLPlayerGameStats, NFLGame.game_date, NFLGame.season)
        .join(NFLGame, NFLPlayerGameStats.game_id == NFLGame.id)
        .filter(NFLPlayerGameStats.player_id.in_(list(player_ids)))
    )
    if before_date:
        q = q.filter(
            NFLGame.game_date < before_date,
            NFLGame.game_date >= before_date - timedelta(days=USAGE_LOOKBACK_DAYS),
        )
    rows = q.order_by(desc(NFLGame.game_date)).all()
    by_player = {}
    for stat, _d, gseason in rows:
        by_player.setdefault(str(stat.player_id), []).append((stat, gseason))
    out = {}
    for pid, items in by_player.items():
        pos = positions.get(pid)
        current = [st for st, gs in items
                   if team_abbr and st.team_abbr == team_abbr and (season is None or gs == season)]
        current = current[:USAGE_CURRENT_GAMES]
        recent = [st for st, _ in items][:USAGE_GAMES]
        if current:
            snaps = sum(float(x.offense_snaps or 0) for x in current) / len(current)
            score = sum(_usage_score(pos, x) for x in current) / len(current)
            out[pid] = (snaps, len(current), team_abbr, score)
        elif recent:
            snaps = sum(float(x.offense_snaps or 0) for x in recent) / len(recent)
            score = PRIOR_TEAM_DISCOUNT * sum(_usage_score(pos, x) for x in recent) / len(recent)
            out[pid] = (snaps, len(recent), recent[0].team_abbr, score)
    return out


# Ruled out for this game, or as good as: these players drop below every
# healthy player in their position group, so the backup reads as QB1.
NFL_INACTIVE_STATUSES = {"Out", "Doubtful"}
# Last week's Out carries into this week until this week's report says
# otherwise: the Friday game status is days away when the week starts, and a
# starter who was out on Sunday is still out on Wednesday far more often than not.
CARRIED_OUT = "Out last week"
FULL_PRACTICE = "full participation in practice"


def _apply_nfl_injuries(db: Session, ranked, season: int, week: int):
    """
    Tag each player with his injury status for THIS game's week and re-rank
    each position group with the unavailable at the bottom.

    Unavailable = Out or Doubtful on this week's report, or Out last week with
    nothing on this week's report yet that clears him (no game status and not
    a full practice). The demoted player stays listed - with his tag - so a
    user looking for him finds him and sees why he isn't the starter; the man
    behind him takes his rank and his place in the default view.
    """
    ids = [p.id for p in ranked]
    rows = (db.query(NFLInjury.player_id, NFLInjury.week, NFLInjury.report_status, NFLInjury.practice_status)
            .filter(NFLInjury.player_id.in_(ids), NFLInjury.season == season,
                    NFLInjury.week.in_([week, week - 1])).all())
    this_week = {pid: (status, practice) for pid, wk, status, practice in rows if wk == week}
    last_out = {pid for pid, wk, status, _ in rows if wk == week - 1 and status == "Out"}
    for p in ranked:
        status, practice = this_week.get(p.id, (None, None))
        if status:
            p.injury_status = status
        elif p.id in last_out and FULL_PRACTICE not in str(practice or "").lower():
            p.injury_status = CARRIED_OUT
        else:
            p.injury_status = None

    out = []
    groups = {}
    for p in ranked:
        groups.setdefault(p.position_group, []).append(p)
    for group, members in groups.items():
        down = lambda p: p.injury_status in NFL_INACTIVE_STATUSES or p.injury_status == CARRIED_OUT  # noqa: E731
        if not any(down(p) for p in members):
            out.extend(members)
            continue
        was_primary = {p.id for p in members if p.is_primary}
        healthy = [p for p in members if not down(p)]
        hurt = [p for p in members if down(p)]
        limit = NFL_PRIMARY_DEPTH.get(group, 0)
        for i, p in enumerate(healthy, start=1):
            p.depth_rank = i
            # Moving up into a starting slot because the starter is out makes
            # him primary even with few snaps on record - that's the point.
            p.is_primary = i <= limit
        for j, p in enumerate(hurt, start=len(healthy) + 1):
            p.depth_rank = j
            # Still shown in the default view if he was a starter, tagged.
            p.is_primary = p.id in was_primary
        out.extend(healthy + hurt)
    return out


def _apply_depth_overrides(db: Session, ranked, team_abbr):
    """Hand-set ranks (nfl_depth_overrides) beat the heuristic within a group."""
    rows = {r.player_id: r.rank for r in db.query(NFLDepthOverride).filter(NFLDepthOverride.team_abbr == team_abbr)}
    if not rows:
        return ranked
    groups = {}
    for p in ranked:
        groups.setdefault(p.position_group, []).append(p)
    out = []
    for group, members in groups.items():
        pinned = sorted((p for p in members if str(p.id) in rows), key=lambda p: rows[str(p.id)])
        rest = [p for p in members if str(p.id) not in rows]
        ordered = list(rest)
        for p in pinned:
            ordered.insert(min(max(rows[str(p.id)] - 1, 0), len(ordered)), p)
        limit = NFL_PRIMARY_DEPTH.get(group, 0)
        exempt = group in NFL_USAGE_EXEMPT_GROUPS
        for i, p in enumerate(ordered, start=1):
            p.depth_rank = i
            # An override says "he plays", whatever his box scores say.
            p.is_primary = i <= limit and (exempt or str(p.id) in rows or (p.usage is not None and p.usage > 0))
        out.extend(ordered)
    return out


def _nba_usage(db: Session, player_ids, before_date):
    """Minutes per game for these players, from their own last appearances."""
    if not player_ids:
        return {}

    q = (
        db.query(
            PlayerGameStats.player_id,
            PlayerGameStats.minutes_played,
            PlayerGameStats.team_id,
            Game.game_date,
        )
        .join(Game, PlayerGameStats.game_id == Game.id)
        .filter(
            PlayerGameStats.player_id.in_(list(player_ids)),
            PlayerGameStats.minutes_played > 0,
        )
    )
    if before_date:
        q = q.filter(
            Game.game_date < before_date,
            Game.game_date >= before_date - timedelta(days=USAGE_LOOKBACK_DAYS),
        )
    rows = q.order_by(desc(Game.game_date)).all()
    return _summarise_usage(rows, USAGE_GAMES)


def _league_or_400(league: str):
    league_id = (league or "").lower()
    sport = sport_registry.LEAGUE_TO_SPORT.get(league_id)
    if sport is None or not leagues.is_live(league_id):
        names = ", ".join(f"'{lg.id}'" for lg in leagues.live())
        raise HTTPException(400, f"Unknown league '{league}'. Use one of {names}.")
    return sport


@app.get("/leagues")
def list_leagues():
    """
    The leagues this server serves, from core/leagues.py - so the frontend's
    league switcher is a list it's given, not literals it has to keep in step.
    Planned leagues are omitted until their data and engines exist.
    """
    today = clock.sports_today()
    return [
        {
            "id": lg.id,
            "name": lg.name,
            "short_name": lg.short_name,
            "sport": lg.sport,
            "storage": lg.storage,
            "in_season": lg.in_season(today),
            "season_starts": (lambda d: d.isoformat() if d else None)(lg.season_starts(today)),
            "markets": list(lg.markets),
        }
        for lg in leagues.live()
    ]


_STATUS = {"at": 0.0, "value": None}
STATUS_TTL = 300


@app.get("/status")
def data_status(db: Session = Depends(get_db)):
    """
    How current each live league's data is (Dec 2026): games that should have a result and
    don't (and when the first should have finished), and when posted lines were last fetched.
    No page said when its data was last updated, so a refresh that failed or ran late looked
    current. Cached 5 minutes in process. Pages pick their own grace period: NFL box scores
    routinely land the next morning.
    """
    import time as _t
    from sqlalchemy import func
    from core import results_due
    if _STATUS["value"] is not None and _t.monotonic() - _STATUS["at"] < STATUS_TTL:
        return _STATUS["value"]
    waiting = results_due.waiting(db)
    lines = dict(db.query(PropLine.league, func.max(PropLine.fetched_at)).group_by(PropLine.league).all())

    def iso(t):
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).isoformat() if t else None
    value = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "leagues": {lg.id: {"results_waiting": waiting.get(lg.id, {}).get("games", 0),
                            "results_due_since": iso(waiting.get(lg.id, {}).get("since")),
                            "lines_updated_at": iso(lines.get(lg.id))}
                    for lg in leagues.live()},
    }
    _STATUS.update(at=_t.monotonic(), value=value)
    return value


def _nba_matchup(db: Session, game: Game, team_names: dict) -> MatchupOut:
    return MatchupOut(
        game_id=game.id,
        league="nba",
        game_date=game.game_date,
        home_team_id=game.home_team_id,
        home_team_name=team_names.get(game.home_team_id, {}).get("name"),
        home_team_abbr=team_names.get(game.home_team_id, {}).get("abbr"),
        home_score=game.home_team_score,
        away_team_id=game.away_team_id,
        away_team_name=team_names.get(game.away_team_id, {}).get("name"),
        away_team_abbr=team_names.get(game.away_team_id, {}).get("abbr"),
        away_score=game.away_team_score,
        is_final=game.home_team_score is not None and game.away_team_score is not None,
        # Playoffs: the series, "(3-1)". Otherwise the regular-season record.
        home_record=(series[0] if (series := records.nba_series(db, game))
                     else records.nba(db, game.game_date).get(game.home_team_id)),
        away_record=(series[1] if series else records.nba(db, game.game_date).get(game.away_team_id)),
        start_at=clock.iso_utc(getattr(game, "start_time", None)),
        # From The Odds API (odds/fetch.py); home margin, + = home favoured.
        spread_line=getattr(game, "spread_line", None),
        total_line=getattr(game, "total_line", None),
        kickoff_time=(clock.now_et(game.start_time).strftime("%H:%M")
                      if getattr(game, "start_time", None) else None),
        home_brand=team_names.get(game.home_team_id, {}).get("brand"),
        away_brand=team_names.get(game.away_team_id, {}).get("brand"),
    )


def _nfl_records(game: NFLGame) -> dict:
    db = object_session(game)
    return records.nfl(db, game.season) if db is not None else {}


def _nfl_matchup(game: NFLGame, teams_by_abbr: dict) -> MatchupOut:
    home = teams_by_abbr.get(game.home_team_abbr)
    away = teams_by_abbr.get(game.away_team_abbr)
    return MatchupOut(
        game_id=game.id,
        league="nfl",
        game_date=game.game_date,
        season=game.season,
        week=game.week,
        home_team_id=getattr(home, "id", None),
        home_team_name=getattr(home, "team_name", None),
        home_team_abbr=game.home_team_abbr,
        home_score=game.home_score,
        away_team_id=getattr(away, "id", None),
        away_team_name=getattr(away, "team_name", None),
        away_team_abbr=game.away_team_abbr,
        away_score=game.away_score,
        is_final=game.home_score is not None and game.away_score is not None,
        home_record=_nfl_records(game).get(game.home_team_abbr),
        away_record=_nfl_records(game).get(game.away_team_abbr),
        home_brand=branding.nfl_team_brand(home) if home else branding.team_brand(game.home_team_abbr),
        away_brand=branding.nfl_team_brand(away) if away else branding.team_brand(game.away_team_abbr),
        kickoff_time=getattr(game, "kickoff_time", None),
        # nflverse gives an Eastern date + wall clock; as a UTC instant the
        # client can show it in the viewer's own zone.
        start_at=clock.iso_utc(clock.start_utc(game.game_date, getattr(game, "kickoff_time", None))),
        spread_line=getattr(game, "spread_line", None),
        total_line=getattr(game, "total_line", None),
    )


@app.get("/schedule", response_model=List[MatchupOut])
def get_schedule(
    league: str = Query(..., description="'nba' or 'nfl'"),
    days: int = Query(8, ge=1, le=60, description="Look-ahead window in days."),
    db: Session = Depends(get_db),
):
    """
    Upcoming matchups, so the user never types a team name or picks home/away -
    both come from the schedule.

    If nothing is scheduled inside the window it returns the NEXT scheduled
    slate (e.g. opening night, once the schedule is out); only when nothing is
    scheduled at all does it fall back to the most recent completed slate.
    `is_final` and the dates tell the client which it got.
    """
    lg_id = (league or "").lower()
    if lg_id in leagues.LEAGUES and leagues.get(lg_id).storage == "gamelines" and leagues.is_live(lg_id):
        from gamelines import engine as gl_engine
        return [MatchupOut(**{k: v for k, v in m.items() if k in MatchupOut.model_fields})
                for m in gl_engine.schedule(db, lg_id, days)]
    sport = _league_or_400(league)
    # Eastern, not the server's UTC date - see core/clock.py. And a game
    # stays listed until it has a result (up to a day after its date), so a
    # game in progress is still there for live / second-half bets.
    today = clock.sports_today()
    horizon = today + timedelta(days=days)
    floor = clock.listing_floor(today)

    if sport == Sport.BASKETBALL:
        teams = {
            t.id: {"name": t.full_name, "abbr": t.abbreviation,
                   "brand": branding.nba_team_brand(t)}
            for t in db.query(Team).all()
        }
        upcoming = (
            db.query(Game)
            .filter(Game.game_date >= floor, Game.game_date <= horizon,
                    or_(Game.game_date >= today, Game.home_team_score.is_(None)))
            .order_by(asc(Game.game_date))
            .all()
        )
        if not upcoming:
            # Nothing inside the window: the NEXT scheduled date first. The
            # NBA publishes its schedule in August, so from then until opening
            # night the right answer is the opener - showing June's Finals as
            # "this week" (which this did until Sept 2026) is last season.
            next_date = (
                db.query(func.min(Game.game_date))
                .filter(Game.game_date > horizon, Game.home_team_score.is_(None))
                .scalar()
            )
            if next_date is not None:
                upcoming = (
                    db.query(Game).filter(Game.game_date == next_date)
                    .order_by(asc(Game.game_date)).all()
                )
                return [_nba_matchup(db, g, teams) for g in upcoming]
            # No future schedule at all: the most recent PLAYED date. (Without
            # the score filter this once took the latest date in the table -
            # the last day of a season that hadn't started.)
            last_date = (
                db.query(func.max(Game.game_date))
                .filter(Game.home_team_score.isnot(None),
                        Game.game_date < today)
                .scalar()
            )
            if last_date is None:
                return []
            upcoming = (
                db.query(Game)
                .filter(Game.game_date == last_date)
                .order_by(asc(Game.game_date))
                .all()
            )
        return [_nba_matchup(db, g, teams) for g in upcoming]

    teams_by_abbr = {t.team_abbr: t for t in db.query(NFLTeam).all()}
    upcoming = (
        db.query(NFLGame)
        .filter(NFLGame.game_date >= floor, NFLGame.game_date <= horizon,
                or_(NFLGame.game_date >= today, NFLGame.home_score.is_(None)))
        .order_by(asc(NFLGame.game_date), asc(NFLGame.kickoff_time))
        .all()
    )
    if not upcoming:
        # NFL is week-structured, so fallbacks are whole weeks - a Sunday
        # slate spans Thursday to Monday. The next scheduled week first (the
        # offseason, once the schedule is out); the last played week only
        # when nothing is scheduled.
        nxt = (
            db.query(NFLGame.season, NFLGame.week)
            .filter(NFLGame.game_date > horizon, NFLGame.home_score.is_(None))
            .order_by(asc(NFLGame.game_date))
            .first()
        )
        if nxt is not None:
            upcoming = (
                db.query(NFLGame)
                .filter(NFLGame.season == nxt.season, NFLGame.week == nxt.week)
                .order_by(asc(NFLGame.game_date)).all()
            )
            return [_nfl_matchup(g, teams_by_abbr) for g in upcoming]
        latest = (
            db.query(NFLGame.season, NFLGame.week)
            .filter(NFLGame.home_score.isnot(None))
            .order_by(desc(NFLGame.season), desc(NFLGame.week))
            .first()
        )
        if latest is None:
            return []
        upcoming = (
            db.query(NFLGame)
            .filter(NFLGame.season == latest.season, NFLGame.week == latest.week)
            .order_by(asc(NFLGame.game_date))
            .all()
        )
    return [_nfl_matchup(g, teams_by_abbr) for g in upcoming]


def _gamelines_roster(db: Session, league: str, game_id: int) -> MatchupRoster:
    """Leagues stored in the generic tables (NHL, MLB...): same shape as the
    NFL/NBA roster, so the matchup screen works unchanged (gamelines/props.py)."""
    from gamelines import engine as gl_engine, props as gl_props, sports as gl_sports
    g = db.query(LeagueGame).filter(LeagueGame.league == league, LeagueGame.id == game_id).first()
    if g is None:
        raise HTTPException(404, "Game not found.")
    teams = gl_engine._teams(db, [g.home_team_id, g.away_team_id])
    m = gl_engine.matchup(g, teams)

    def side(team_id, is_home):
        t = teams.get(team_id)
        out = []
        for r in gl_props.roster(db, league, g, team_id, is_home):
            out.append(RosterPlayer(**{k: v for k, v in r.items() if k in RosterPlayer.model_fields},
                                    team_abbr=getattr(t, "abbr", None), team_color=getattr(t, "color", None)))
        avail_status.attach(db, league, out)        # injury statuses (item 27)
        return out
    return MatchupRoster(
        matchup=MatchupOut(**{k: v for k, v in m.items() if k in MatchupOut.model_fields}),
        home_players=side(g.home_team_id, True), away_players=side(g.away_team_id, False),
        player_props=list(gl_props.MARKETS.get(league, {}).keys()),
        team_props=list(gl_sports.markets(league)),
    )


@app.get("/matchups/{game_id}/roster", response_model=MatchupRoster)
def get_matchup_roster(
    game_id: int,
    league: str = Query(..., description="'nba' or 'nfl'"),
    db: Session = Depends(get_db),
):
    """
    Both rosters for one game, plus the markets available for that league.

    `league` is required rather than inferred: basketball_games.id and
    nfl_games.id are independent integer sequences that overlap heavily, so a
    bare game id names two different games.
    """
    lg_id = (league or "").lower()
    if lg_id in leagues.LEAGUES and leagues.get(lg_id).storage == "gamelines" and leagues.is_live(lg_id):
        return _gamelines_roster(db, lg_id, game_id)
    sport = _league_or_400(league)

    if sport == Sport.BASKETBALL:
        game = db.query(Game).filter(Game.id == game_id).first()
        if game is None:
            raise HTTPException(404, "Game not found.")
        teams = {
            t.id: {"name": t.full_name, "abbr": t.abbreviation,
                   "brand": branding.nba_team_brand(t)}
            for t in db.query(Team).all()
        }
        matchup = _nba_matchup(db, game, teams)

        def nba_roster(team_id: int, is_home: bool) -> List[RosterPlayer]:
            # Current ESPN roster when it's loaded (database/nba_rosters.py):
            # right on opening night and straight after trades. For a game
            # already played, who actually appeared is the truth instead.
            played = bool(game.home_team_score is not None or game.away_team_score is not None)
            current = [] if played else (
                db.query(Player.id, Player.full_name).filter(Player.team_id == team_id)
                .order_by(Player.full_name).all())
            since = (game.game_date or date.today()) - timedelta(days=NBA_ROSTER_LOOKBACK_DAYS)
            rows = current or (
                db.query(Player.id, Player.full_name)
                .join(PlayerGameStats, PlayerGameStats.player_id == Player.id)
                .join(Game, PlayerGameStats.game_id == Game.id)
                .filter(
                    PlayerGameStats.team_id == team_id,
                    Game.game_date >= since,
                    Game.game_date <= (game.game_date or date.today()),
                    PlayerGameStats.minutes_played > 0,
                )
                .distinct()
                .order_by(Player.full_name)
                .all()
            )
            abbr = teams.get(team_id, {}).get("abbr")
            positions = dict(db.query(Player.id, Player.position).filter(Player.id.in_([r.id for r in rows]))) if rows else {}
            players = [
                RosterPlayer(id=r.id, name=r.full_name, team_id=team_id,
                             team_abbr=abbr, is_home=is_home, position=positions.get(r.id),
                             headshot_url=branding.nba_headshot(r.id),
                             team_color=(teams.get(team_id, {}).get("brand") or {}).get("color"))
                for r in rows
            ]
            # No positions in basketball_players, so there's one group and the
            # top of the rotation by minutes is what gets shown.
            nba_props = list(NBA_PROP_ORDER)
            ranked_nba = _rank_by_usage(
                players,
                _nba_usage(db, [p.id for p in players], game.game_date),
                group_of=lambda p: "ALL",
                primary_limit=lambda _group: NBA_PRIMARY_COUNT,
            )
            # basketball_players has no position column, so there is no basis
            # for scoping markets per player. Same list for everyone, set
            # explicitly so the client reads one field across both leagues.
            for p in ranked_nba:
                p.props = nba_props
            avail_status.attach(db, "nba", ranked_nba)      # injury statuses (item 27)
            return ranked_nba

        return MatchupRoster(
            matchup=matchup,
            home_players=nba_roster(game.home_team_id, True),
            away_players=nba_roster(game.away_team_id, False),
            player_props=list(NBA_PROP_ORDER),
            team_props=list(TEAM_VALID_STATS.keys()),
        )

    game = db.query(NFLGame).filter(NFLGame.id == game_id).first()
    if game is None:
        raise HTTPException(404, "Game not found.")
    teams_by_abbr = {t.team_abbr: t for t in db.query(NFLTeam).all()}
    matchup = _nfl_matchup(game, teams_by_abbr)

    # Only players on a roster NOW (football/roster.py). nfl_players spans five
    # seasons, so filtering on team alone listed retired players - Philip
    # Rivers as the Colts' QB1.
    current_season = db.query(func.max(NFLPlayer.roster_season)).scalar()

    def nfl_roster(abbr: str, is_home: bool) -> List[RosterPlayer]:
        team = teams_by_abbr.get(abbr)
        rows = [
            p for p in (
                db.query(NFLPlayer)
                .filter(
                    NFLPlayer.team_abbr == abbr,
                    NFLPlayer.position.in_(NFL_PROP_POSITIONS),
                )
                .order_by(NFLPlayer.position, NFLPlayer.display_name)
                .all()
            )
            if nfl_roster_rules.is_current(p.roster_season, p.roster_status, current_season)
        ]
        players = [
            RosterPlayer(id=p.id, name=p.display_name, position=p.position,
                         team_id=getattr(team, "id", None), team_abbr=abbr,
                         is_home=is_home,
                         headshot_url=branding.nfl_headshot(p),
                         team_color=branding.nfl_team_brand(team)["color"])
            for p in rows
        ]
        ranked = _rank_by_usage(
            players,
            _nfl_usage(db, [p.id for p in players], game.game_date, team_abbr=abbr, season=game.season,
                       positions={str(p.id): p.position for p in players}),
            group_of=lambda p: NFL_POSITION_GROUP.get((p.position or "").upper(), "OTHER"),
            primary_limit=lambda group: NFL_PRIMARY_DEPTH.get(group, 0),
            usage_exempt=NFL_USAGE_EXEMPT_GROUPS,
        )
        ranked = _apply_depth_overrides(db, ranked, abbr)
        if game.season is not None and game.week is not None and ranked:
            ranked = _apply_nfl_injuries(db, ranked, game.season, game.week)
        # ESPN's live report on top of nflverse's weekly one: the worse wins.
        avail_status.attach(db, "nfl", ranked)
        for p in ranked:
            p.props = nfl_props_for_position(p.position)
        # Read like a depth chart: QBs first, then backs, receivers, tight ends.
        order = {g: i for i, g in enumerate(NFL_GROUP_ORDER)}
        ranked.sort(key=lambda p: (order.get(p.position_group, 99), p.depth_rank))
        return ranked

    return MatchupRoster(
        matchup=matchup,
        home_players=nfl_roster(game.home_team_abbr, True),
        away_players=nfl_roster(game.away_team_abbr, False),
        player_props=[*NFL_VALID_PLAYER_STATS.keys(), *NFL_DERIVED_STATS],
        team_props=list(NFL_VALID_TEAM_STATS.keys()),
    )


# --- Social: profiles, follows, boards, copy (definitions: core/social.py) ---

class _ProfileUpdate(BaseModel):
    username: Optional[str] = Field(None, max_length=40)
    visibility: Optional[str] = Field(None, max_length=20)


class _AgeConfirmation(BaseModel):
    confirmed: bool


class _CopyCheck(BaseModel):
    bet_ids: List[int] = Field(..., max_length=200)


class _AvatarUpload(BaseModel):
    # Ceiling only: the handler gives the friendly "too large" (300 KB image).
    data: str = Field(..., max_length=600_000)


AVATAR_MAX_BYTES = 300_000
# Recognised by their first bytes, not the client's claim - only real images
# are stored and served, always with their true type and nosniff.
_AVATAR_MAGIC = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


def _avatar_type(raw: bytes) -> Optional[str]:
    for magic, mime in _AVATAR_MAGIC:
        if raw.startswith(magic):
            return mime
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _avatar_url(u: User) -> Optional[str]:
    return f"/avatars/{u.username}?v={u.avatar_version or 0}" if u.avatar and u.username else None


def _user_by_name(db, username: str) -> User:
    u = db.query(User).filter(User.username == (username or "").lower().lstrip("@")).first()
    if u is None:
        raise HTTPException(404, "No user with that username.")
    return u


def _profile_out(db, viewer: User, u: User) -> dict:
    visible = social.can_view(db, viewer, u)
    return {
        "username": u.username,
        "avatar_url": _avatar_url(u),
        "visibility": u.visibility or "private",
        "is_you": viewer.id == u.id,
        "followers": db.query(Follow).filter(Follow.followee_id == u.id).count(),
        "following": db.query(Follow).filter(Follow.follower_id == u.id).count(),
        "is_following": social.follows(db, viewer.id, u.id),
        "follows_you": social.follows(db, u.id, viewer.id),
        "can_view": visible,
        "stats": social.profile_stats(db, u.id) if visible else None,
        # Your own profile only: whether you've confirmed the minimum age.
        **({"age_confirmed": age.confirmed(u), "min_age": age.MIN_AGE} if viewer.id == u.id else {}),
    }


@app.get("/me/profile")
def my_profile(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return _profile_out(db, current_user, current_user)


@app.get("/admin/metrics/history/week")
def admin_history_week(season: int, week: int, league: str = Query("nfl"), db: Session = Depends(get_db),
                       current_user: User = Depends(get_current_user)):
    """Past Weeks' technical scorecard (MAE, bias, calibration, coverage...) - dev mode only (23e)."""
    from billing.entitlements import is_admin
    from history import report as history_report
    from history.routes import _league as history_league
    if not is_admin(current_user):
        raise HTTPException(403, "Admins only.")
    return history_report.week_report(db, history_league(league), season, week)


@app.get("/me/settings")
def my_settings(current_user: User = Depends(get_current_user)):
    """Display settings that follow the user across devices (core/user_settings.py)."""
    return user_settings.get(current_user)


@app.patch("/me/settings")
def update_my_settings(body: dict, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return user_settings.update(db, current_user, body)


@app.post("/me/age-confirmation")
def confirm_my_age(body: _AgeConfirmation, db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    """The account holder confirms they're MIN_AGE or older (core/age.py)."""
    if not body.confirmed:
        raise HTTPException(400, f"Field Day accounts are for people {age.MIN_AGE} or older.")
    age.confirm(db, current_user)
    return {"age_confirmed": True, "min_age": age.MIN_AGE}


@app.get("/me/export")
def export_my_data(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Everything stored about your account, as JSON (core/account.py)."""
    from fastapi.responses import JSONResponse
    return JSONResponse(account.export(db, current_user),
                        headers={"Content-Disposition": 'attachment; filename="fieldday-data.json"'})


@app.delete("/me")
def delete_my_account(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Delete your account and everything in it: bets, follows, profile (core/account.py).
    Field Pass billing is cancelled first; if Stripe can't be reached the
    account is NOT deleted, so nobody keeps being charged for a gone account."""
    from billing.stripe_billing import BillingError
    try:
        return account.delete(db, current_user)
    except BillingError as exc:
        raise HTTPException(exc.status, exc.message)
    except Exception as exc:  # noqa: BLE001 - Stripe/network
        if type(exc).__module__.startswith("stripe"):
            print(f"⚠️  delete account: Stripe cancel failed: {exc}")
            raise HTTPException(502, "Couldn't cancel your Field Pass billing, so the account wasn't deleted. "
                                     "Try again in a minute or email support@fielddayplays.com.")
        raise


@app.patch("/me/profile")
def update_my_profile(body: _ProfileUpdate, db: Session = Depends(get_db),
                      current_user: User = Depends(get_current_user)):
    if body.username is not None:
        name = social.normalise_username(body.username)
        if name is None:
            raise HTTPException(400, "Usernames are 3-20 characters: letters, numbers and _.")
        taken = db.query(User.id).filter(User.username == name, User.id != current_user.id).first()
        if taken:
            raise HTTPException(409, "That username is taken.")
        current_user.username = name
    if body.visibility is not None:
        if body.visibility not in social.VISIBILITIES:
            raise HTTPException(400, f"Visibility must be one of {', '.join(social.VISIBILITIES)}.")
        current_user.visibility = body.visibility
    db.commit()
    return _profile_out(db, current_user, current_user)


@app.put("/me/avatar")
def put_avatar(body: _AvatarUpload, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    import base64
    head, _, payload = (body.data or "").partition(",")
    if not head.startswith("data:image/") or ";base64" not in head:
        raise HTTPException(400, "Send the picture as an image data URL.")
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        raise HTTPException(400, "That picture couldn't be read.")
    if len(raw) > AVATAR_MAX_BYTES:
        raise HTTPException(413, "That picture is too large.")
    mime = _avatar_type(raw)
    if mime is None:
        raise HTTPException(400, "Use a JPEG, PNG or WebP picture.")
    current_user.avatar, current_user.avatar_type = raw, mime
    current_user.avatar_version = (current_user.avatar_version or 0) + 1
    db.commit()
    return _profile_out(db, current_user, current_user)


@app.delete("/me/avatar")
def delete_avatar(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    current_user.avatar, current_user.avatar_type = None, None
    current_user.avatar_version = (current_user.avatar_version or 0) + 1
    db.commit()
    return _profile_out(db, current_user, current_user)


@app.get("/avatars/{username}")
def get_avatar(username: str, db: Session = Depends(get_db)):
    """Public so <img> can load it (no auth header). Only ever an image we validated."""
    from fastapi.responses import Response
    u = db.query(User).filter(User.username == (username or "").lower()).first()
    if u is None or not u.avatar:
        raise HTTPException(404, "No picture.")
    return Response(content=u.avatar, media_type=u.avatar_type or "image/jpeg", headers={
        "Cache-Control": "public, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'",
    })


@app.get("/users/search")
def search_users(q: str = Query("", max_length=20), db: Session = Depends(get_db),
                 current_user: User = Depends(get_current_user)):
    prefix = (q or "").strip().lower().lstrip("@")
    if len(prefix) < 2:
        return []
    rows = (db.query(User).filter(User.username.isnot(None), User.username.like(f"{prefix}%"))
            .order_by(User.username).limit(20).all())
    return [{"username": r.username, "avatar_url": _avatar_url(r)} for r in rows]


@app.get("/me/following")
def my_following(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    rows = (db.query(User).join(Follow, Follow.followee_id == User.id)
            .filter(Follow.follower_id == current_user.id).order_by(User.username).all())
    out = []
    for u in rows:
        visible = social.can_view(db, current_user, u)
        stats = social.profile_stats(db, u.id) if visible else None
        out.append({"username": u.username, "avatar_url": _avatar_url(u), "can_view": visible,
                    "win_rate": stats["all_time"]["win_rate"] if stats else None,
                    "streak": stats["streak"] if stats else None})
    return out


@app.get("/users/{username}")
def user_profile(username: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return _profile_out(db, current_user, _user_by_name(db, username))


@app.post("/users/{username}/follow")
def follow_user(username: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    u = _user_by_name(db, username)
    if u.id == current_user.id:
        raise HTTPException(400, "You can't follow yourself.")
    if not social.follows(db, current_user.id, u.id):
        db.add(Follow(follower_id=current_user.id, followee_id=u.id))
        db.commit()
    return _profile_out(db, current_user, u)


@app.delete("/users/{username}/follow")
def unfollow_user(username: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    u = _user_by_name(db, username)
    db.query(Follow).filter_by(follower_id=current_user.id, followee_id=u.id).delete()
    db.commit()
    return _profile_out(db, current_user, u)


@app.get("/users/{username}/slips", response_model=List[SlipOut])
def user_slips(username: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Someone's slips - same shape as your own history - if they let you see them."""
    u = _user_by_name(db, username)
    if not social.can_view(db, current_user, u):
        raise HTTPException(403, "This profile is private.")
    bets = (db.query(Bet).filter(Bet.user_id == u.id, Bet.deleted_at.is_(None))
            .order_by(desc(Bet.created_at), desc(Bet.id)).limit(300).all())
    return [SlipOut(**{**g, "bets": [serialize_bet(db, b) for b in g["bets"]]}) for g in slips.group(bets)]


@app.get("/leaderboard")
def leaderboard(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    # Its OWN cache. It shared _BOARD_CACHE with Game Radar, whose eviction
    # reads k[2] - this 2-tuple key raised IndexError there, so every Game
    # Radar request 500'd once anyone had opened the leaderboard (Oct 2026).
    key = clock.sports_today().isoformat()
    hit = _LEADERBOARD_CACHE.get(key)
    if hit and _time.monotonic() - hit[0] < 300:
        return hit[1]
    result = social.boards(db)
    _LEADERBOARD_CACHE.clear()
    _LEADERBOARD_CACHE[key] = (_time.monotonic(), result)
    return result


def _leg_started(db, bet: Bet) -> bool:
    gid = bet.game_ref
    if not gid or not str(gid).isdigit():
        return False
    gid = int(gid)
    if bet.league == "nfl":
        g = db.query(NFLGame).filter(NFLGame.id == gid).first()
        return bool(g) and (g.home_score is not None or clock.has_started(
            clock.iso_utc(clock.start_utc(g.game_date, g.kickoff_time))))
    if bet.league == "nba":
        g = db.query(Game).filter(Game.id == gid).first()
        return bool(g) and (g.home_team_score is not None or clock.has_started(clock.iso_utc(g.start_time)))
    g = db.query(LeagueGame).filter(LeagueGame.id == gid).first()
    return bool(g) and (g.home_score is not None or clock.has_started(clock.iso_utc(g.start_time)))


@app.post("/copy-check")
def copy_check(body: _CopyCheck, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Re-validate someone's legs before copying them onto your slip - never
    replay a stale slip blindly. Per leg:
      started      the game has kicked off or finished - can't be copied
      out          the player is ruled out (NFL injury report)
      line_moved   a posted line exists and differs; copy at current_line
      ok           copy as is
    """
    bets = db.query(Bet).filter(Bet.id.in_(body.bet_ids), Bet.deleted_at.is_(None)).all()
    if not bets:
        raise HTTPException(404, "Nothing to copy.")
    owners = {b.user_id for b in bets}
    for owner_id in owners:
        owner = db.query(User).get(owner_id)
        if not social.can_view(db, current_user, owner):
            raise HTTPException(403, "This profile is private.")
    out = []
    for b in bets:
        sync_generic_refs(b)
        item = {"bet_id": b.id, "status": "ok", "current_line": b.line, "message": None}
        if _leg_started(db, b):
            item.update(status="started", message="Game has started")
        elif b.subject_kind == "player":
            if b.league == "nfl" and b.opponent_team_id is not None:
                proj = get_nfl_player_projection(db, str(b.subject_ref), b.opponent_team_id, b.prop_type, bool(b.is_home))
                if isinstance(proj, dict) and "error" in proj:
                    item.update(status="unavailable", message="No longer projected")
                elif projection_field(proj, "analysis", "is_unavailable"):
                    item.update(status="out", message="Ruled out")
            if item["status"] == "ok":
                posted = odds_lookup.lines_for(db, b.league, b.subject_ref, b.prop_type)
                if posted and float(posted[0]["line"]) != float(b.line):
                    item.update(status="line_moved", current_line=float(posted[0]["line"]),
                                message=f"Line moved {b.line:g} → {float(posted[0]['line']):g} ({posted[0]['book_name']})")
        out.append(item)
    return out


# --- Slate board, every league ----------------------------------------------
#
# The week's games sorted by facts read off the posted lines (gamelines/board.py
# builds it). CFB's rows come from league_games; NFL and NBA rows from the same
# schedule the Games screen shows, with the team-points models for the "where
# our model disagrees" section. Cached per league per day: two team
# projections per game is the slow part.
_BOARD_CACHE: dict = {}
_LEADERBOARD_CACHE: dict = {}
BOARD_TTL_SECONDS = 15 * 60


def _model_margin(db, sport, home_id, away_id):
    try:
        if sport == Sport.FOOTBALL:
            h = get_nfl_team_projection_points_only(db, home_id, away_id, True)
            a = get_nfl_team_projection_points_only(db, away_id, home_id, False)
            hp, ap = getattr(h, "projected_stat", None), getattr(a, "projected_stat", None)
        else:
            h = get_team_projection(db, home_id, away_id, "TEAM_POINTS", True)
            a = get_team_projection(db, away_id, home_id, "TEAM_POINTS", False)
            hp = h.get("projected_stat") if isinstance(h, dict) else getattr(h, "projected_stat", None)
            ap = a.get("projected_stat") if isinstance(a, dict) else getattr(a, "projected_stat", None)
        return float(hp) - float(ap) if hp is not None and ap is not None else None
    except Exception as exc:  # noqa: BLE001 - a missing model number drops one row from one section
        print(f"⚠️  board model margin skipped: {type(exc).__name__}: {exc}")
        return None


@app.get("/board")
def get_board(
    league: str = Query(...),
    days: int = Query(8, ge=1, le=21),
    db: Session = Depends(get_db),
):
    """The slate board for any live league. Not picks - see gamelines/board.py."""
    if leagues.is_live(league) and leagues.get(league).storage == "gamelines":
        return slate_board.board(db, league, days)
    sport = _league_or_400(league)
    key = (league, days, clock.sports_today().isoformat())
    hit = _BOARD_CACHE.get(key)
    if hit and _time.monotonic() - hit[0] < BOARD_TTL_SECONDS:
        return hit[1]
    matchups = [m for m in get_schedule(league=league, days=days, db=db)
                if not m.is_final and not clock.has_started(m.start_at)]
    # This week's slate only (NBA: tonight's), the same rule Top Picks uses -
    # an 8-day window reaches into next week's Thursday game otherwise
    # (reported Oct 2026: next week's game in Upset Alert).
    matchups = _current_slate(matchups, sport)
    rows = []
    for m in matchups:
        has_line = m.spread_line is not None and m.total_line is not None
        rows.append({
            "matchup": m.model_dump(), "home_id": m.home_team_id, "away_id": m.away_team_id,
            "home_name": m.home_team_name, "away_name": m.away_team_name,
            "margin": m.spread_line, "total": m.total_line,
            "model_margin": _model_margin(db, sport, m.home_team_id, m.away_team_id) if has_line else None,
        })
    result = slate_board.build(league, rows, len(matchups), days)
    for old in [k for k in _BOARD_CACHE if k[2] != key[2]]:
        _BOARD_CACHE.pop(old, None)
    _BOARD_CACHE[key] = (_time.monotonic(), result)
    return result


# --- Top picks --------------------------------------------------------------
#
# One headline market per position. Every prop for every player on every slate
# is roughly two thousand projections, each several database round-trips - a
# request that takes minutes. These are the markets people actually bet, and
# the list is a starting point rather than an exhaustive scan: a user who
# wants a receiver's longest reception opens his card.
# Widened Oct 2026 from two markets per position to the ones DFS apps and books
# commonly post. Every market still has to clear the same rules (bookable
# role, bookable line, gap, probability band) - more markets means more
# candidates, not looser picks.
TOP_PICK_MARKETS = {
    "QB": ["PASSING_YARDS", "PASSING_TDS", "PASS_COMPLETIONS", "PASS_ATTEMPTS",
           "INTERCEPTIONS", "RUSHING_YARDS", "PASS_RUSH_YARDS"],
    "RB": ["RUSHING_YARDS", "RUSHING_ATTEMPTS", "RECEPTIONS", "RECEIVING_YARDS", "RUSH_REC_YARDS"],
    "WR": ["RECEIVING_YARDS", "RECEPTIONS", "LONGEST_RECEPTION"],
    "TE": ["RECEIVING_YARDS", "RECEPTIONS", "LONGEST_RECEPTION"],
    "K": ["KICKING_POINTS", "FIELD_GOALS_MADE"],
}
NBA_TOP_PICK_MARKETS = ["PTS", "REB", "AST", "3PM", "STL", "BLK", "TOV", "PRA", "PR", "PA", "RA"]

# One game's list ("the best bets in this game"): up to this many, and up to
# two markets per player - a slate-wide list keeps one per player so a single
# opinion can't fill it, but within one game the user wants the full menu.
GAME_PICKS_LIMIT = 10
GAME_PICKS_PER_PLAYER = 2

# Highest probability a pick can SHOW: raw model probabilities above 70% are
# pulled back to what such picks actually hit (core/top_picks.calibrated), so
# the strongest disagreements are listed - first - instead of withheld.
TOP_PICK_MAX_PROBABILITY = 85

# A pick is only interesting if the model DISAGREES with recent form, since
# that is where a posted line would differ from the projection. Below this the
# model is just restating the player's average back at him.
TOP_PICK_MIN_GAP_SDS = 0.15


def _current_slate(matchups, sport):
    """
    Narrow a look-ahead window to the slate being played NOW.

    The window is a blunt instrument: eight days of NFL spans two week numbers
    every time it crosses a Tuesday, so the list would mix this Sunday's games
    with next Sunday's and rank them together. Nobody is betting both at once,
    and the older week's picks are the stale ones that would sit at the top by
    the time the week turned over.

    NFL has an explicit week number, so use it - the EARLIEST week still
    unplayed, not the smallest number present, because a window opened on a
    Monday still contains the tail of the current week alongside the start of
    the next.

    NBA has no weeks. Games run most nights and a "slate" means tonight, so it
    scopes to the first date with unplayed games instead. Using a week there
    would be inventing a concept the sport doesn't have.

    "Unplayed" means NOT STARTED, not "no score yet": scores only land with
    the next data refresh, so once tonight's last game tipped off the slate
    used to stay pinned to tonight - every game skipped as started - and the
    sport vanished from Top Picks and Playbook until morning.
    """
    unplayed = [m for m in matchups
                if m.home_score is None and not clock.has_started(getattr(m, "start_at", None))]
    if not unplayed:
        return []

    if sport == Sport.FOOTBALL:
        weeks = [m.week for m in unplayed if m.week is not None]
        if weeks:
            current = min(weeks)
            return [m for m in unplayed if m.week == current]
        # No week numbers (a schedule that didn't ingest them) - fall back to
        # the date rule rather than returning everything.

    dates = [m.game_date for m in unplayed if m.game_date is not None]
    if not dates:
        return unplayed
    first = min(dates)
    return [m for m in unplayed if m.game_date == first]


# --- Top Picks cache -----------------------------------------------------------
#
# Top Picks projects every bookable player on the slate: seconds of work whose
# answer only changes when the data refresh runs. The Home screen shows it on
# every visit, so it's cached per (league, window, limit, day) for
# TOP_PICKS_CACHE_SECONDS (default 10 minutes; 0 disables).
#
# Cached at the ROUTE, not in get_top_picks itself, so direct calls - the tests,
# anything internal - always compute fresh. In-process and per-instance, which
# is all a single free-tier instance needs; the worst case after a refresh is a
# list up to ten minutes stale.
import time as _time  # noqa: E402

_TOP_PICKS_CACHE: dict = {}
_TOP_PICKS_BUILT: dict = {}     # key -> when that list was built (UTC ISO), for the X-Computed-At header
WINDY_OVER_HOLD_MPH = 20.0   # forecast/game wind above this: no featured passing/receiving OVERs


# The route computes the longest list it serves and slices it (select() is greedy, so the first
# 25 of 100 are the 25), and the window falls into two buckets: the slate is the next two days with
# games, so the window only matters when those are more than 8 days out. Before (Dec 2026) every
# `days` x `limit` pair was its own cache key and its own computation - 3,000 per league per day -
# in the one heavy slot: a few requests a minute with new values kept Top Picks busy for everyone.
TOP_PICKS_MAX_LIMIT = 100


def _top_picks_window(days: int, game_id) -> int:
    return 8 if days <= 8 and game_id is None else 30


def _keep_top_picks(key, picks) -> None:
    # Bounded: drop entries from previous days before adding a new one.
    for old_key in [k for k in _TOP_PICKS_CACHE if k[3] != key[3]]:
        _TOP_PICKS_CACHE.pop(old_key, None)
        _TOP_PICKS_BUILT.pop(old_key, None)
    _TOP_PICKS_CACHE[key] = (_time.monotonic(), picks)
    _TOP_PICKS_BUILT[key] = datetime.now(timezone.utc).isoformat()


def warm_top_picks() -> int:
    """
    Queue a background build of each live sport's slate list (what the Picks page asks for) when
    it's missing or stale, so no visitor builds it: NBA's was 18 s cold in production (Dec 2026),
    and the first request of the day, after a deploy or after an injury change paid it. The in-app
    poller calls this after every injury check (availability/poller.py). Returns how many it queued.
    """
    from core import heavy
    ttl = _top_picks_ttl()
    if not ttl:
        return 0
    queued = 0
    for lg in leagues.live():
        if not lg.has_player_markets:
            continue
        key = (lg.id, 8, TOP_PICKS_MAX_LIMIT, clock.sports_today().isoformat(), None)
        hit = _TOP_PICKS_CACHE.get(key)
        if hit and _time.monotonic() - hit[0] < ttl:
            continue

        def build(s, key=key, league=lg.id):
            _keep_top_picks(key, get_top_picks(league=league, days=8, limit=TOP_PICKS_MAX_LIMIT, game_id=None, db=s))
        queued += heavy.in_background(f"top-picks:{key}", build)     # same name as the route's: never twice
    return queued


def _top_picks_ttl() -> int:
    try:
        return max(0, int(os.getenv("TOP_PICKS_CACHE_SECONDS", "600")))
    except ValueError:
        return 600


@app.get("/top-picks", response_model=List[TopPick])
def top_picks_route(
    league: str = Query(..., description="'nba' or 'nfl'"),
    days: int = Query(8, ge=1, le=30),
    limit: int = Query(25, ge=1, le=100),
    game_id: Optional[int] = Query(None, description="Only this game's picks."),
    db: Session = Depends(get_db),
    response: Response = None,
):
    ttl = _top_picks_ttl()
    want, days, limit = limit, _top_picks_window(days, game_id), TOP_PICKS_MAX_LIMIT
    # game_id LAST so the day-eviction below (k[3]) still reads the date.
    key = (league, days, limit, clock.sports_today().isoformat(), game_id)
    def cached():
        hit = _TOP_PICKS_CACHE.get(key)
        return hit[1] if ttl and hit and _time.monotonic() - hit[0] < ttl else None

    def keep(picks):
        _keep_top_picks(key, picks)

    def built():
        # When the list served was built: pages can say "Updated 4 min ago" (Dec 2026).
        if response is not None:
            response.headers["X-Computed-At"] = _TOP_PICKS_BUILT.get(key) or datetime.now(timezone.utc).isoformat()

    found = cached()
    if found is not None:
        built()
        return found[:want]
    # One heavy computation at a time (core/heavy.py: the OOM kills, 1 Dec 2026).
    from core import heavy
    stale = _TOP_PICKS_CACHE.get(key) if ttl else None
    if stale is not None:
        # Past its TTL: serve it now and rebuild behind this request.
        heavy.in_background(f"top-picks:{key}", lambda s: keep(
            get_top_picks(league=league, days=days, limit=limit, game_id=game_id, db=s)))
        built()
        return stale[1][:want]
    kind, picks = heavy.run(
        lambda: ("computed", get_top_picks(league=league, days=days, limit=limit, game_id=game_id, db=db)),
        recheck=lambda: (("cached", h) if (h := cached()) is not None else None))
    if kind == "computed" and ttl:
        keep(picks)
    built()
    return picks[:want]


def get_top_picks(
    league: str = Query(..., description="'nba' or 'nfl'"),
    days: int = Query(8, ge=1, le=30),
    limit: int = Query(25, ge=1, le=100),
    game_id: Optional[int] = None,
    db: Session = Depends(get_db),
    with_waiting: bool = False,
):
    """
    The model's strongest disagreements with recent form, across every
    upcoming matchup - or, with game_id, within that one game (same rules,
    so a game's picks are exactly the slate's picks for that game, plus any
    the slate-wide limit had cut).

    NOT an edge ranking. There is no odds feed, so there is no book price to
    subtract and nothing here says the market is wrong. What it ranks is the
    gap between the projection and the player's own recent average, measured
    in standard deviations - a proxy for the posted line, because props track
    recent form closely.

    Why the line isn't simply the projection: it cannot be. A line AT the
    projection is a coin flip by construction, so every pick would sit at ~50%
    and the ranking would carry no information. Using recent form as the line
    is what makes the probabilities differ from each other at all.

    Probabilities above 70% are pulled back to what such picks have actually
    hit (core/top_picks.calibrated) - the model is measurably over-confident
    there - and ranked by gap, so the strongest disagreements lead.
    """
    lg_id = (league or "").lower()
    if lg_id in leagues.LEAGUES and leagues.get(lg_id).storage == "gamelines":
        if not (leagues.is_live(lg_id) and leagues.get(lg_id).has_player_markets):
            raise HTTPException(400, f"No player picks for '{league}'.")
        return _gamelines_top_picks(db, lg_id, days, limit, game_id, with_waiting)
    sport = _league_or_400(league)
    matchups = get_schedule(league=league, days=days, db=db)
    if game_id is not None:
        # One game: no slate trimming - it's the game the user asked about.
        matchups = [m for m in matchups if m.game_id == game_id]
    else:
        matchups = _current_slate(matchups, sport)
    candidates = []
    try:
        posted_lines = odds_lookup.preload(db, league)
    except Exception as exc:  # noqa: BLE001 - picks still work on recent form
        print(f"⚠️  posted lines unavailable for picks: {type(exc).__name__}: {exc}")
        posted_lines = lambda subject, market: []  # noqa: E731

    for matchup in matchups:
        # A finished game has nothing left to bet, and a game already under
        # way is priced off pre-game projections - wrong for a live bet. It
        # stays on the schedule (for 1H/2H lookups); it leaves Top Picks.
        if matchup.home_score is not None or clock.has_started(matchup.start_at):
            continue
        label = f"{matchup.away_team_abbr} @ {matchup.home_team_abbr}"
        try:
            roster = get_matchup_roster(game_id=matchup.game_id, league=league, db=db)
        except HTTPException:
            continue
        # Strong wind forecast (football/weather.py): passing/receiving OVERs
        # aren't featured. The tested wind cut is modest (8% at 25 mph, 12%
        # at most) and windy-game receiving was still over-projected after it,
        # so an OVER there is the pick most likely to be wrong. KC @ BUF,
        # 26 Nov 2026: Allen projected 248, threw 81.
        windy = False
        if sport != Sport.BASKETBALL:
            from football import weather as _weather
            _g = db.get(NFLGame, matchup.game_id)
            _w = _weather.live_wind(_g)
            windy = (_g is not None and _w is not None and _w > WINDY_OVER_HOLD_MPH
                     and (_g.roof or "").lower() not in ("dome", "closed", "open", "retractable"))

        for player in [*roster.home_players, *roster.away_players]:
            if sport == Sport.BASKETBALL:
                group = None
                markets = NBA_TOP_PICK_MARKETS
            else:
                group = NFL_POSITION_GROUP.get((player.position or "").upper(), "")
                markets = TOP_PICK_MARKETS.get(group, [])

            # Would a sportsbook list props on this player at all? Checked
            # BEFORE projecting: it's the relevance rule, and it's also most of
            # the speed-up, since a WR4 or TE2 costs a full projection and
            # could never be shown. See core/top_picks.py.
            if not markets or not top_picks.is_bookable_role(
                league, group, getattr(player, "depth_rank", None),
                getattr(player, "usage", None),
            ):
                continue

            opponent_id = (
                matchup.away_team_id if player.is_home else matchup.home_team_id
            )
            if opponent_id is None:
                continue

            for prop in markets:
                try:
                    if sport == Sport.BASKETBALL:
                        proj = get_player_projection(
                            db, player.id, opponent_id, prop, player.is_home
                        )
                    else:
                        proj = get_nfl_player_projection(
                            db, str(player.id), opponent_id, prop, player.is_home
                        )
                except Exception:
                    continue

                projected = projection_field(proj, "projected_stat")
                recent = projection_field(proj, "analysis", "recent_avg")
                upper = projection_field(proj, "upper_bound")
                if projected is None or recent is None or upper is None:
                    continue

                # A player ruled Out or Doubtful never reaches this list:
                # across 2022-2025, 4,572 `Out` designations produced zero
                # box-score lines. Checked here rather than in the engine
                # because it is an availability decision, not a projection one.
                # Questionable players stay eligible (the flat 0.907 haircut
                # failed its out-of-sample test and is off - see
                # NFLProjectionConfig.w_availability).
                if projection_field(proj, "analysis", "is_unavailable"):
                    continue
                # A QB whose role just changed (a backup now starting, or a
                # benched starter). Mac Jones, Nov 2026: 61.7 yards vs a 211.5
                # line, shown as a 93% UNDER. The starter lookback now fixes
                # the projection, but calibration on these games is still ~18
                # points off (vs ~4 overall), so they aren't FEATURED
                # (docs/ABSENCE-ANALYSIS-PLAN.md, "QB role change").
                if group == "QB" and (projection_field(proj, "analysis", "role_changed")
                                      or projection_field(proj, "analysis", "qb_lookback")):
                    continue

                # upper_bound is projected + sd, so this recovers sd without
                # the engines having to expose it.
                sd = upper - projected
                if sd <= 0 or recent <= 0:
                    continue

                # A line DFS apps / books actually posted beats a stand-in:
                # use it when there is one (odds/), else recent form.
                posted = posted_lines(player.id, prop)
                if posted:
                    line, line_book = float(posted[0]["line"]), posted[0]["book"]
                else:
                    line, line_book = top_picks.stand_in_line(recent), None
                    if not top_picks.is_bookable_line(prop, line):
                        continue
                # Far from the BOOK's line: the book likely knows something we
                # don't (core/line_gap.py), so it isn't featured.
                if line_book and line_gap.level(projected, line, sd) == "major":
                    continue

                gap_sds = (projected - line) / sd
                if abs(gap_sds) < TOP_PICK_MIN_GAP_SDS:
                    continue

                # The side comes from the PROBABILITY, not `projected > line`.
                # For a skewed market those disagree, and the old rule put an
                # OVER the model rated 49% on the live list.
                direction, probability = top_picks.favoured_side(
                    hit_probability(projected, sd, line, "OVER", market=prop)
                )
                probability = round(top_picks.calibrated(probability))
                # And drop the pick if the projection points the other way:
                # "projected 58 vs line 60, OVER" reads as a contradiction,
                # and it only happens when the pick is near a coin flip.
                if (direction == "OVER") != (projected > line):
                    continue
                if not top_picks.offered_side(line, direction):
                    continue                     # 0.5 lines are over-only
                if windy and direction == "OVER":
                    from core import environment as _env
                    if _env.scales_with_wind(NFL_VALID_PLAYER_STATS.get(prop, "")):
                        continue
                if probability < top_picks.MIN_PROBABILITY:
                    continue
                if probability > TOP_PICK_MAX_PROBABILITY:
                    continue

                pick = TopPick(
                    league=league,
                    game_id=matchup.game_id,
                    game_date=matchup.game_date,
                    week=matchup.week,
                    matchup=label,
                    player_id=player.id,
                    player_name=player.name,
                    position=player.position,
                    depth_rank=getattr(player, "depth_rank", None),
                    team_abbr=player.team_abbr,
                    headshot_url=getattr(player, "headshot_url", None),
                    team_color=getattr(player, "team_color", None),
                    is_home=player.is_home,
                    opponent_team_id=opponent_id,
                    prop=prop,
                    line=line,
                    direction=direction,
                    projected=round(projected, 1),
                    recent_avg=round(recent, 1),
                    gap_sds=round(gap_sds, 2),
                    probability=probability,
                    line_book=line_book,
                    status=getattr(player, "injury_status", None),
                )
                candidates.append(top_picks.Candidate(
                    player_id=player.id, game_id=matchup.game_id,
                    score=abs(gap_sds), probability=probability, pick=pick,
                ))

    # One pick per player (his strongest) and a cap per game. Receiving yards
    # and receptions for one receiver are nearly the same bet, so listing both
    # double-counted a single opinion. One game's list allows two per player.
    # Rookies / call-ups with fewer than 5 games: their "recent form" is a
    # game or two, so the chance looks confident on almost no data. Filtered
    # before select() so the list fills with players we can read. Play of the
    # Day and Playbook use this list, so they inherit it (core/experience.py).
    candidates = experience.drop_new_players(db, league, candidates)
    # Back from an absence (missed his team's last 3 games): projected from old form (core/experience.py).
    candidates = experience.drop_returning(db, league, candidates)
    return _finish_picks(candidates, limit, game_id, with_waiting)


# Markets ranked for NHL/MLB picks: the ones books post for nearly everyone
# in the role, so a pick is something you could actually bet.
GAMELINES_PICK_MARKETS = {
    "skater": ["SHOTS_ON_GOAL", "POINTS"], "goalie": ["SAVES"],
    "batter": ["HITS", "TOTAL_BASES"], "pitcher": ["PITCHER_STRIKEOUTS", "PITCHER_OUTS"],
    "player": ["POINTS", "REBOUNDS", "ASSISTS"],          # WNBA
    # CFB passed its calibration check (docs/ABSENCE-ANALYSIS-PLAN.md, 2 Dec 2026); the
    # attempts / completions / rush + rec markets passed the extra-markets check (same day).
    # Passing TDs didn't (underpowered): tracked, not picked.
    "passer": ["PASSING_YARDS", "PASS_ATTEMPTS", "PASS_COMPLETIONS"],
    "rusher": ["RUSHING_YARDS", "RUSHING_ATTEMPTS", "RUSH_REC_YARDS"],
    "receiver": ["RECEIVING_YARDS", "RECEPTIONS"],
    # Soccer shots / saves: on by Daniel's override (same plan doc): level with NHL, which is
    # live unchecked; its fresh check decides whether they stay. Passes and tackles passed
    # the extra-markets check.
    "forward": ["SHOTS", "SHOTS_ON_TARGET"],
    "midfielder": ["SHOTS", "SHOTS_ON_TARGET", "PASSES", "TACKLES"],
    "defender": ["SHOTS", "SHOTS_ON_TARGET", "PASSES", "TACKLES"], "keeper": ["SAVES"],
}


def _finish_picks(candidates, limit, game_id, with_waiting=False):
    """
    The last step for every sport. Item 27d: a player ruled Out never makes
    the list; one with an uncertain status (Questionable, Doubtful, Day-to-day)
    is held back as "Waiting on news" until it settles - this list feeds Top
    Picks, Playbook and Play of the Day, so all three are gated here at once.
    """
    ok, waiting = avail_status.split(candidates)
    if game_id is not None:
        n = min(limit, GAME_PICKS_LIMIT) if limit else GAME_PICKS_LIMIT
        picks = top_picks.select(ok, n, per_player=GAME_PICKS_PER_PLAYER, per_game=GAME_PICKS_LIMIT)
    else:
        picks = top_picks.select(ok, limit)
    if not with_waiting:
        return picks
    return {"picks": picks, "waiting": top_picks.select(waiting, WAITING_LIMIT)}


WAITING_LIMIT = 10


def _gamelines_top_picks(db: Session, league: str, days: int, limit: int, game_id: Optional[int],
                         with_waiting: bool = False):
    """Top Picks for leagues in the generic tables (gamelines/props.py): same
    rules as NFL/NBA - recent form (or a posted line) as the line, ranked by
    the gap in standard deviations, probability capped."""
    import math as _math
    from gamelines import props as gl_props
    matchups = get_schedule(league=league, days=days, db=db)
    if game_id is not None:
        matchups = [m for m in matchups if m.game_id == game_id]
    else:
        # The current slate: the first two days with games still to start. Not just
        # "no score yet": games in progress, or yesterday's not yet settled, filled
        # both days and emptied the list (NHL, 1 Dec 2026: 30 Nov unsettled + 1 Dec live).
        dates = sorted({m.game_date for m in matchups
                        if m.home_score is None and not clock.has_started(m.start_at)})[:2]
        matchups = [m for m in matchups if m.game_date in dates]
    try:
        posted_lines = odds_lookup.preload(db, league)
    except Exception:  # noqa: BLE001
        posted_lines = lambda subject, market: []  # noqa: E731
    candidates = []
    for matchup in matchups:
        if matchup.home_score is not None or clock.has_started(matchup.start_at):
            continue
        try:
            roster = _gamelines_roster(db, league, matchup.game_id)
        except HTTPException:
            continue
        for player in [*roster.home_players, *roster.away_players]:
            if not player.is_primary:
                continue
            opponent_id = matchup.away_team_id if player.is_home else matchup.home_team_id
            for prop in GAMELINES_PICK_MARKETS.get(player.position_group or "", []):
                p = gl_props.project(db, league, int(player.id), prop, opponent_id)
                if p is None or p["games"] < 5:
                    continue
                mean, sd = p["mean"], _math.sqrt(max(p["var"], 1e-9))
                recent = [g["value"] for g in p["recent_games"][:10]]
                recent_avg = sum(recent) / len(recent) if recent else None
                posted = posted_lines(player.id, prop)
                if posted:
                    line, line_book = float(posted[0]["line"]), posted[0]["book"]
                elif recent_avg:
                    line, line_book = top_picks.stand_in_line(recent_avg), None
                else:
                    continue
                if line_book and line_gap.level(mean, line, sd) == "major":
                    continue                     # far from the book's line (core/line_gap.py)
                if line < 0.5:
                    continue
                gap = (mean - line) / sd
                if abs(gap) < TOP_PICK_MIN_GAP_SDS:
                    continue
                direction, probability = top_picks.favoured_side(
                    gl_props.over_prob(gl_props.market(league, prop), mean, p["var"], line))
                probability = round(top_picks.calibrated(probability))
                if (direction == "OVER") != (mean > line):
                    continue
                if not top_picks.offered_side(line, direction):
                    continue                     # under 0.5 points/goals isn't offered
                if not (top_picks.MIN_PROBABILITY <= probability <= TOP_PICK_MAX_PROBABILITY):
                    continue
                pick = TopPick(
                    league=league, game_id=matchup.game_id, game_date=matchup.game_date, week=None,
                    matchup=f"{matchup.away_team_abbr} @ {matchup.home_team_abbr}",
                    player_id=player.id, player_name=player.name, position=player.position,
                    depth_rank=player.depth_rank, team_abbr=player.team_abbr,
                    headshot_url=player.headshot_url, team_color=player.team_color,
                    is_home=player.is_home, opponent_team_id=opponent_id, prop=prop, line=line,
                    direction=direction, projected=round(mean, 1), recent_avg=round(recent_avg or 0, 1),
                    gap_sds=round(gap, 2), probability=probability, line_book=line_book,
                    status=getattr(player, "injury_status", None),
                )
                candidates.append(top_picks.Candidate(player_id=player.id, game_id=matchup.game_id,
                                                      score=abs(gap), probability=probability, pick=pick))
    candidates = experience.drop_new_players(db, league, candidates)   # see get_top_picks
    candidates = experience.drop_returning(db, league, candidates)
    return _finish_picks(candidates, limit, game_id, with_waiting)


@app.get("/nfl/data-status")
def check_nfl_data_status(db: Session = Depends(get_db)):
    """Check if NFL data is populated"""
    player_count = db.query(NFLPlayer).count()
    team_count = db.query(NFLTeam).count()
    return {
        "players": player_count,
        "teams": team_count,
        "has_data": player_count > 0 and team_count > 0
    }

# --- Projection result access ---------------------------------------------
#
# The two engines return DIFFERENT SHAPES for the same kind of answer:
#
#   basketball.get_player_projection / get_team_projection -> plain dict
#   football.get_nfl_player_projection / get_nfl_team_projection
#       -> a Pydantic response model on success,
#          a bare {"error": "..."} dict on failure.
#
# Every summary endpoint below has to read `projected_stat` out of whichever it
# gets. Assuming one shape produces no exception against the other - just
# `None` for every stat - so the failure surfaces as an empty projection grid
# in the UI with nothing in the logs. That has now happened in both directions:
# first with `hasattr(proj, 'projected_stat')` against the NBA dicts, then with
# `isinstance(proj, dict)` against the NFL models. Hence one accessor that
# doesn't care.
def projection_field(proj, *path):
    """Read a nested value from a projection result, dict or model."""
    if proj is None:
        return None
    # An error result is a dict with an "error" key, in both engines.
    if isinstance(proj, dict) and "error" in proj:
        return None

    current = proj
    for key in path:
        if current is None:
            return None
        current = current.get(key) if isinstance(current, dict) else getattr(current, key, None)
    return current


# --- Basketball Projections ---
def _attach_market_lines(db, proj, league, player_id, prop_type):
    """Posted lines from The Odds API (odds/). Never fails the projection."""
    try:
        lines = odds_lookup.lines_for(db, league, player_id, prop_type)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️  market lines skipped: {type(exc).__name__}: {exc}")
        return
    if isinstance(proj, dict):
        if "error" not in proj:
            proj["market_lines"] = lines
    elif proj is not None and hasattr(proj, "market_lines"):
        proj.market_lines = [MarketLine(**x) for x in lines]


@app.post("/projections/player", response_model=NBAPlayerProjectionResponse)
def create_player_projection(player_id: int, opponent_team_id: int, prop_type: str, is_home: bool, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    proj = get_player_projection(db, player_id, opponent_team_id, prop_type, is_home, line, direction)
    _attach_market_lines(db, proj, "nba", player_id, prop_type)
    if "error" in proj:
        raise HTTPException(status_code=404, detail=proj["error"])
    return proj

@app.get("/projections/summary", response_model=NBAPlayerProjectionSummary)
def get_player_projection_summary(player_id: int, opponent_team_id: int, is_home: bool, db: Session = Depends(get_db)):
    summary = {}
    for prop_key in [*PLAYER_VALID_STATS.keys(), *NBA_COMPOSITE_STATS.keys()]:
        proj = get_player_projection(db, player_id, opponent_team_id, prop_key, is_home=is_home)
        value = projection_field(proj, "projected_stat")
        if value is not None:
            summary_key = prop_key.upper().replace('_MADE', 'M').replace('_ATTEMPTED', 'A')
            summary[summary_key] = value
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
        value = (
            projection_field(proj, "analysis", "winner_name")
            if prop_key == 'MONEYLINE'
            else projection_field(proj, "projected_stat")
        )
        if value is not None:
            summary[prop_key] = value
    return summary

# --- Football Projections ---
@app.post("/nfl/projections/player", response_model=NFLPlayerProjectionResponse)
def create_nfl_player_projection(player_id: str, opponent_team_id: int, prop_type: str, is_home: bool = True, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    proj = get_nfl_player_projection(db, player_id, opponent_team_id, prop_type, is_home, line, direction)
    if "error" in proj:
        raise HTTPException(status_code=404, detail=proj["error"])
    _attach_market_lines(db, proj, "nfl", player_id, prop_type)
    return proj

@app.post("/nfl/projections/team", response_model=NFLTeamProjectionResponse)
def create_nfl_team_projection(team_id: int, opponent_team_id: int, prop_type: str, is_home: bool = True, line: Optional[float] = None, direction: Optional[str] = None, db: Session = Depends(get_db)):
    proj = get_nfl_team_projection(db, team_id, opponent_team_id, prop_type, is_home, line, direction)
    if "error" in proj:
        raise HTTPException(status_code=404, detail=proj["error"])
    return proj

# NFL Summary endpoints (similar to NBA)
@app.get("/nfl/players/{player_id}/markets")
def nfl_player_markets(player_id: str, db: Session = Depends(get_db)):
    """
    Every market this player has actually recorded something in over his last
    10 games - for "+ Add stat" (a receiver who also runs the ball gets
    rushing attempts). Markets with no history stay hidden, so the picker
    isn't padded with zeros. `default` = already in his position's list.
    """
    from football.projection_engine import NFL_COMPOSITE_STATS, NFL_RATE_STATS, _fetch_recent
    rows = _fetch_recent(db, player_id, 10)
    if not rows:
        return []
    has = lambda col: any((getattr(r, col, 0) or 0) > 0 for r in rows)  # noqa: E731
    position = db.query(NFLPlayer.position).filter(NFLPlayer.id == player_id).scalar()
    defaults = set(nfl_props_for_position(position))
    out = []
    for key, col in NFL_VALID_PLAYER_STATS.items():
        if has(col):
            out.append(key)
    for key, weights in NFL_COMPOSITE_STATS.items():
        if sum(1 for c in weights if has(c)) >= (2 if len(weights) > 1 else 1):
            out.append(key)
    for key, spec in NFL_RATE_STATS.items():
        if has(spec[1]):
            out.append(key)
    if has("rushing_tds") or has("receiving_tds"):
        out.append(NFL_ANYTIME_TD)
    return [{"market": k, "default": k in defaults} for k in dict.fromkeys(out)]


@app.get("/nfl/projections/summary/player", response_model=NFLPlayerProjectionSummary)
def get_nfl_player_projection_summary(player_id: str, opponent_team_id: int, is_home: bool = True, db: Session = Depends(get_db)):
    summary = {}
    # Only the markets this player's POSITION is offered - the same list the
    # roster sends the UI to render (nfl_props_for_position). It used to
    # project all 25 for everyone, so a receiver's summary computed passing
    # yards, kicking points and completion % and threw them away: roughly half
    # the work of the slowest endpoint in the app, for tiles nobody sees. An
    # unknown position still gets everything.
    position = db.query(NFLPlayer.position).filter(NFLPlayer.id == player_id).scalar()
    for prop_key in nfl_props_for_position(position):
        try:
            proj = get_nfl_player_projection(db, player_id, opponent_team_id, prop_key, is_home)
            value = projection_field(proj, "projected_stat")
            if value is not None:
                summary[prop_key] = value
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
            value = (
                projection_field(proj, "analysis", "winner_name")
                if prop_key == 'MONEYLINE'
                else projection_field(proj, "projected_stat")
            )
            if value is not None:
                summary[prop_key] = value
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
#
# POST /seed-database was removed (Sept 2026 audit, 0.3). It let anyone holding
# a query-string password - which defaulted to "changeme", and a real-looking
# value of which was committed in DEPLOYMENT.md - TRUNCATE the NFL tables and
# start a ~2GB rebuild on a 512MB instance: the 15 September outage, on demand.
#
# Seeding runs in .github/workflows/weekly-refresh.yml, on a runner with room
# for it. For a manual run, use that workflow's "Run workflow" button, or run
# `python -m database.data_seeder` locally against the production URL.
#
# The API no longer imports the seeder at all, which also keeps nfl_data_py and
# the seeding code out of the web process's 512MB.


def table_row_counts():
    """
    Row counts after a seed, per sport.

    A seed that reports success while having written nothing is this project's
    signature failure - it happened for three consecutive runs when
    DATABASE_URL was unset and the seeder silently targeted a local database.
    A count that never changes is the tell, so it is recorded every time.
    """
    counts = {"football": {}, "basketball": {}}
    tables = {
        "football": ["nfl_teams", "nfl_players", "nfl_games", "nfl_player_game_stats"],
        "basketball": ["basketball_teams", "basketball_players", "basketball_games",
                       "basketball_player_game_stats"],
    }
    try:
        with engine.connect() as conn:
            for sport, names in tables.items():
                for name in names:
                    try:
                        counts[sport][name] = conn.execute(
                            text(f"SELECT COUNT(*) FROM {name}")
                        ).scalar()
                    except Exception:
                        counts[sport][name] = None
            counts["football"]["upcoming_fixtures"] = conn.execute(
                text("SELECT COUNT(*) FROM nfl_games WHERE home_score IS NULL")
            ).scalar()
            counts["basketball"]["upcoming_fixtures"] = conn.execute(
                text("SELECT COUNT(*) FROM basketball_games WHERE home_team_score IS NULL")
            ).scalar()
    except Exception as e:
        print(f"⚠️  Could not read row counts: {e}")
    return counts


@app.get("/seed-status")
def get_seed_status(db: Session = Depends(get_db)):
    recent = (
        db.query(SeedRun).order_by(desc(SeedRun.started_at)).limit(10).all()
    )
    return {
        # Kept for .github/scripts/seed_verdict.py, which reads it. Nothing in
        # the web process seeds any more, so it is always False here.
        "running": False,
        "recent_runs": [
            {
                "sport": r.sport,
                "status": r.status,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
                "error": r.error,
                "row_counts": json.loads(r.row_counts) if r.row_counts else None,
            }
            for r in recent
        ],
    }

# --- Home, directory, discovery (items 19-20) ---
from hub import routes as hub_routes  # noqa: E402
from hub.cache import HubCache  # noqa: E402,F401  (create_all)
hub_routes.register(app, get_db, get_current_user)
# Field Pass: entitlements, comped accounts, admin grants (launch step 10).
from billing import routes as billing_routes  # noqa: E402
from billing.models import AuditLog, EntitlementGrant, Subscription  # noqa: E402,F401  (create_all)
from hub.play_of_day import PlayOfDay  # noqa: E402,F401  (create_all)
billing_routes.register(app, get_db, get_current_user)
# Playbook: the slip generator (item 24).
from playbook import routes as playbook_routes  # noqa: E402
playbook_routes.register(app, get_db, get_current_user)


# --- Static frontend (single-service deployment) ---
#
# Registered LAST on purpose. FastAPI matches routes in registration order, so
# every API route above is checked before this catch-all. Anything left over is
# either a real build asset or a client-side route like /history, which must
# return index.html so a browser refresh doesn't 404.
class _HashedAssets(StaticFiles):
    """
    Vite names every build file by a hash of its contents, so a file never changes under its
    name: browsers and Cloudflare can keep it a year. Without a header of ours they got
    Cloudflare's default 4 hours (Dec 2026), so returning visitors re-fetched the 215 KB bundle
    and a cold edge cache gave a 5.7 s largest paint against 2.2 s warm.
    """
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


if os.path.isdir(FRONTEND_DIST):
    assets_dir = os.path.join(FRONTEND_DIST, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", _HashedAssets(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        candidate = os.path.normpath(os.path.join(FRONTEND_DIST, full_path))
        # Guard against path traversal via ../ in the URL.
        if candidate.startswith(FRONTEND_DIST) and os.path.isfile(candidate):
            return FileResponse(candidate)
        if looks_like_a_file(full_path):
            raise HTTPException(status_code=404, detail="Not found")
        return shell_html(full_path)

    print(f"✅ Serving frontend from {FRONTEND_DIST}")
else:
    print("ℹ️  No built frontend found - running API only (Vite serves the UI in dev)")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))