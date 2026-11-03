"""
What a player's status means for a pick (item 27d).

    out         Out / IR / suspended - never a pick
    uncertain   Questionable, Doubtful, Day-to-day - "Waiting on news": kept off
                Top Picks, Playbook and Play of the Day until it settles
    ok          Probable, available, or not on any report

Doubtful counts as uncertain rather than out on purpose: the spec groups it
with Questionable, and either way it never reaches a featured list.
"""
from typing import Dict, Iterable, List, Optional, Tuple

from availability.espn import AVAILABLE, DAY_TO_DAY, DOUBTFUL, OUT, PROBABLE, QUESTIONABLE
from availability.models import PlayerAvailability

LABELS = {OUT: "Out", DOUBTFUL: "Doubtful", QUESTIONABLE: "Questionable", DAY_TO_DAY: "Day-to-day",
          PROBABLE: "Probable", AVAILABLE: None}
SEVERITY = {OUT: 4, DOUBTFUL: 3, QUESTIONABLE: 2, DAY_TO_DAY: 2, PROBABLE: 1, AVAILABLE: 0}


def code_of(label: Optional[str]) -> Optional[str]:
    """A display label (ours, ESPN's or nflverse's) -> our status code."""
    if not label:
        return None
    lab = str(label).strip().lower()
    if lab.startswith("out") or lab in ("ir", "injured reserve", "suspension", "suspended") or "-il" in lab:
        return OUT
    if "doubtful" in lab:
        return DOUBTFUL
    if "questionable" in lab:
        return QUESTIONABLE
    if "day" in lab and "to" in lab:
        return DAY_TO_DAY
    if "probable" in lab:
        return PROBABLE
    return None


def classify(label: Optional[str]) -> str:
    code = code_of(label)
    if code == OUT:
        return "out"
    if code in (DOUBTFUL, QUESTIONABLE, DAY_TO_DAY):
        return "uncertain"
    return "ok"


def worse(a: Optional[str], b: Optional[str]) -> Optional[str]:
    """Two labels for one player (NFL: nflverse + ESPN) -> the more severe."""
    return max((x for x in (a, b) if x), key=lambda x: SEVERITY.get(code_of(x), 0), default=None)


def current(db, league: str, refs: Iterable, include_available: bool = False) -> Dict[str, dict]:
    """{player_ref: {"status", "label", "reason", "detail", "return_date", "reported_at"}} - newest
    version per player, AVAILABLE ones left out."""
    from sqlalchemy import func
    refs = [str(r) for r in refs if r is not None]
    if not refs:
        return {}
    try:
        newest = (db.query(func.max(PlayerAvailability.id))
                  .filter(PlayerAvailability.league == league, PlayerAvailability.player_ref.in_(refs))
                  .group_by(PlayerAvailability.player_ref))
        rows = db.query(PlayerAvailability).filter(PlayerAvailability.id.in_(newest)).all()
    except Exception as exc:  # noqa: BLE001 - table missing on an old DB: no statuses, not a 500
        db.rollback()
        print(f"⚠️  availability lookup {league}: {type(exc).__name__}: {exc}")
        return {}
    return {r.player_ref: {"status": r.status, "label": LABELS.get(r.status) or r.label, "reason": r.reason,
                           "detail": r.detail, "return_date": r.return_date.isoformat() if r.return_date else None,
                           "reported_at": r.reported_at.isoformat() if r.reported_at else None}
            for r in rows if include_available or r.status != AVAILABLE}


def attach(db, league: str, players) -> None:
    """Set `injury_status` on roster players from the feed. An existing label
    (NFL's nflverse report) is kept unless the feed says something worse."""
    found = current(db, league, [getattr(p, "id", None) for p in players], include_available=True)
    for p in players:
        st = found.get(str(p.id))
        if not st:
            continue
        if st["status"] == AVAILABLE:
            # Cleared by the live feed (NFL lists "Active" once inactives are
            # out): a weekly "Questionable" no longer holds him back. An "Out"
            # from the weekly report still stands.
            if classify(getattr(p, "injury_status", None)) == "uncertain":
                p.injury_status = None
            continue
        p.injury_status = worse(getattr(p, "injury_status", None), st["label"])


def split(candidates: List, status_of=lambda c: getattr(c.pick, "status", None)) -> Tuple[List, List]:
    """Top Picks candidates -> (ok, waiting). Out players are dropped entirely."""
    ok, waiting = [], []
    for c in candidates:
        kind = classify(status_of(c))
        if kind == "ok":
            ok.append(c)
        elif kind == "uncertain":
            waiting.append(c)
    return ok, waiting
