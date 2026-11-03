"""
POST /slips/generate - Playbook (item 24).

Signed in only. Free accounts get FREE_DAILY full generations a day; Field
Pass (paid or comped) is unlimited. Refinements - swapping or removing a leg,
locking legs - don't count. Every call is logged (filters and size, no
results) so we can see which filters and presets people actually use.
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import JSON, Boolean, Column, DateTime, Integer
from sqlalchemy.sql import func

from database.base import Base

FREE_DAILY = 3
MAX_LIST = 50


class PlaybookRun(Base):
    __tablename__ = "playbook_runs"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    counted = Column(Boolean, nullable=False, default=True)
    filters = Column(JSON)
    legs = Column(Integer)


class GenerateIn(BaseModel):
    sports: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    legs: int = Field(3, ge=2, le=8)
    style: Optional[str] = Field(None, max_length=20)        # pre-24g clients; ignored
    include_games: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    exclude_games: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    must_players: List[str] = Field(default_factory=list, max_length=8)
    never_players: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    include_teams: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    exclude_teams: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    include_markets: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    exclude_markets: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    side: str = Field("", pattern="^(|OVER|UNDER)$")
    min_chance: Optional[int] = Field(70, ge=50, le=85)
    max_per_game: int = Field(1, ge=1, le=4)
    one_per_team: bool = False
    window: str = Field("week", pattern="^(today|tomorrow|week)$")
    posted_only: bool = False
    min_games: int = Field(5, ge=0, le=82)
    locked: List[str] = Field(default_factory=list, max_length=8)
    exclude_keys: List[str] = Field(default_factory=list, max_length=MAX_LIST)
    recent_keys: List[str] = Field(default_factory=list, max_length=64)
    seed: Optional[int] = None


def register(app, get_db, get_current_user):
    @app.post("/slips/generate")
    def generate_slip(body: GenerateIn, db=Depends(get_db), user=Depends(get_current_user)):
        from billing.entitlements import has_field_pass
        from core import clock
        from hub import cache, home
        from core.experience import annotate
        from playbook.generator import Filters, generate

        refine = bool(body.locked or body.exclude_keys)
        unlimited = has_field_pass(db, user)
        since = datetime.now(timezone.utc) - timedelta(days=1)
        used = (db.query(PlaybookRun).filter(PlaybookRun.user_id == user.id, PlaybookRun.counted.is_(True),
                                             PlaybookRun.created_at >= since).count())
        if not refine and not unlimited and used >= FREE_DAILY:
            raise HTTPException(429, f"Free accounts get {FREE_DAILY} Playbook slips a day. Field Pass makes it unlimited.")
        pool = cache.get_or_compute(db, "picks", "all", lambda: home.top_picks(db)).get("picks", [])
        pool = annotate(db, pool)
        out = generate(pool, Filters(**body.model_dump(exclude={"style"})), clock.sports_today())
        db.add(PlaybookRun(user_id=user.id, counted=not refine, legs=len(out["legs"]),
                           filters=body.model_dump(exclude={"seed", "recent_keys", "style"})))
        db.commit()
        out["remaining_today"] = None if unlimited else max(0, FREE_DAILY - used - (0 if refine else 1))
        return out
