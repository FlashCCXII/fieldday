"""
Teammates out -> more opportunity for whoever is left (item 27b, pooled v2).

WHY A v2
The NFL v1 (football/redistribution.py) handed an absent player's whole share
to the remaining regulars in proportion to their shares. Measured on games
where a teammate was actually out it made receiving yards WORSE (5 Oct 2026:
MAE +0.6 to +1.3, bias up): in reality only part of the vacated share reaches
the regulars - backups, a different game plan and a worse offence take the
rest. So v2 doesn't assume how much moves. It LEARNS it, pooled across the
league, from games where somebody was out (analysis/absence_fit.py).

THE MODEL (one sport = one opportunity unit: NBA minutes, NFL targets)
For a player `me` and his rotation teammates, each with a baseline (average
opportunity over the team's recent games) and P(out):

    x_same   = sum over absent teammates AT HIS POSITION of
                 vacated x me.base / (present baseline at that position)
    x_other  = sum over ALL absent teammates of
                 vacated x me.base / (present baseline, everyone)

    gain     = alpha_same * x_same + alpha_other * x_other      (opportunity units)
    factor   = (me.base + gain) / me.base, capped

alpha_same = 1, alpha_other = 0 would be "the backup at his position takes
it all"; v1 was roughly alpha_other = 1. The fit says where the truth is.
Multiple absences go in together - x is computed from the full set of who's
missing (shares are renormalised over who's left), not summed one by one.

SAFEGUARDS (the item 27b principles)
  learned       alphas are fitted on past seasons and checked on a held-out
                one before they're used (analysis/absence_fit.py)
  shrunk        alpha_fit x n / (n + SHRINK_K) toward "no change"
  capped        factor <= cap, and never above a sport's ceiling (40 minutes)
  wider range   sd x (1 + gamma_sd x (factor - 1)): a player in a new role is
                harder to call (gamma fitted from residuals, 0 until then)
  off until     coefficients live in core/absence_coeffs.json; with none, or
  proven        with the engines' weight at 0, this is the identity
"""
import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable, List, Optional, Tuple

COEFFS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "absence_coeffs.json")
SHRINK_K = 200          # player-games: alpha is halved at 200 absence observations
POSITION_GROUPS = {
    # NBA (ESPN roster positions)
    "G": "G", "PG": "G", "SG": "G", "F": "F", "SF": "F", "PF": "F", "C": "C", "FC": "F", "GF": "G",
    # NFL pass catchers / backs
    "WR": "WR", "TE": "TE", "RB": "RB", "FB": "RB",
}


@dataclass
class Mate:
    ref: str
    base: float                 # average opportunity (minutes / targets) over the recent window
    pos: Optional[str] = None
    p_out: float = 0.0          # 1 = out, 0 = playing
    name: Optional[str] = None


@dataclass
class Coeffs:
    alpha_same: float = 0.0
    alpha_other: float = 0.0
    gamma_sd: float = 0.0
    cap: float = 1.5
    ceiling: Optional[float] = None     # max opportunity in absolute units (NBA 40 minutes)
    n_train: int = 0
    meta: dict = field(default_factory=dict)

    @property
    def active(self) -> bool:
        return bool(self.alpha_same or self.alpha_other)


def group(pos: Optional[str]) -> Optional[str]:
    return POSITION_GROUPS.get((pos or "").upper()) if pos else None


def features(me: Mate, mates: Iterable[Mate]) -> Tuple[float, float, List[Mate]]:
    """(x_same, x_other, absent) for `me` given his rotation teammates."""
    mates = [m for m in mates if m.ref != me.ref]
    absent = [m for m in mates if m.p_out > 0 and m.base > 0]
    if not absent or me.base <= 0:
        return 0.0, 0.0, absent
    present = [me] + [m for m in mates if m.p_out < 1]
    weight = lambda m: (1 - m.p_out) * m.base if m is not me else me.base  # noqa: E731
    total = sum(weight(m) for m in present)
    my_group = group(me.pos)
    x_same = x_other = 0.0
    for a in absent:
        vacated = a.p_out * a.base
        if total > 0:
            x_other += vacated * me.base / total
        if my_group and group(a.pos) == my_group:
            same_total = sum(weight(m) for m in present if group(m.pos) == my_group)
            if same_total > 0:
                x_same += vacated * me.base / same_total
    return x_same, x_other, absent


def gain(me: Mate, mates: Iterable[Mate], c: Coeffs) -> Tuple[float, List[Mate]]:
    x_same, x_other, absent = features(me, mates)
    return c.alpha_same * x_same + c.alpha_other * x_other, absent


def factor(me: Mate, mates: Iterable[Mate], c: Coeffs) -> Tuple[float, List[Mate]]:
    """The opportunity multiplier for `me` (1.0 = no change) and who's out."""
    g, absent = gain(me, mates, c)
    if not absent or me.base <= 0 or g <= 0:
        return 1.0, absent
    level = me.base + g
    if c.ceiling:
        level = min(level, max(me.base, c.ceiling))
    return min(c.cap, level / me.base), absent


def sd_factor(f: float, c: Coeffs) -> float:
    return 1.0 + c.gamma_sd * max(0.0, f - 1.0)


def shrink(alpha: float, n: int, k: int = SHRINK_K) -> float:
    return alpha * n / (n + k) if n > 0 else 0.0


@lru_cache(maxsize=None)
def _file() -> dict:
    try:
        with open(COEFFS_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def load(sport: str) -> Coeffs:
    """Fitted coefficients for 'nba' / 'nfl' (identity when none are fitted yet)."""
    raw = _file().get(sport) or {}
    known = {k: raw[k] for k in ("alpha_same", "alpha_other", "gamma_sd", "cap", "ceiling", "n_train") if k in raw}
    return Coeffs(**known, meta={k: v for k, v in raw.items() if k not in known})


def reload():
    _file.cache_clear()
