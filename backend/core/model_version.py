"""
A version label for "which model produced this number".

Stamped on every bet at placement (see main._snapshot_model) so a settled bet
can later be compared with what the model said AT THE TIME, not with whatever
the model says after it has changed. It changed twice in September 2026 alone:
the environment layer went in and was switched off, and so was the availability
multiplier.

Two parts:

  ENGINE_REVISION   bumped BY HAND when projection LOGIC changes in a way the
                    configs can't see (a new term, a different distribution,
                    a bug fix that moves numbers). Date-stamped, so it sorts.

  config hash       computed from the projection config dataclasses, so any
                    change to a weight, a half-life or an sd inflation changes
                    the version automatically, with nobody having to remember.
"""

import hashlib
import json
from dataclasses import asdict, is_dataclass

ENGINE_REVISION = "2026.09.22"


def _config_hash(config) -> str:
    payload = (asdict(config) if is_dataclass(config)
               else dict(config) if isinstance(config, dict) else dict(vars(config)))
    blob = json.dumps(payload, sort_keys=True, default=str).encode()
    return hashlib.sha1(blob).hexdigest()[:8]


def model_version(league: str) -> str:
    """E.g. 'nfl-2026.09.22-3f9a1c0b'. Stable for as long as nothing changes."""
    if league == "nfl":
        from football.projection_engine import DEFAULT_CONFIG
    elif league == "nba":
        from basketball.projection_engine import DEFAULT_CONFIG
    else:
        # League-generic game lines: the ratings parameters and pricing SDs
        # ARE the model, so they're what the hash covers.
        from gamelines import pricing, ratings
        from gamelines import props
        DEFAULT_CONFIG = {
            "margin_cap": ratings.MARGIN_CAP, "ridge": ratings.RIDGE,
            "prior_season_weight": ratings.PRIOR_SEASON_WEIGHT,
            "fcs_prior": ratings.FCS_PRIOR, "sds": pricing.SDS.get(league),
            # Player props (NHL, MLB): the engine's knobs are part of the model too.
            "props": {k: getattr(props, k) for k in dir(props)
                      if k.isupper() and isinstance(getattr(props, k), (int, float))},
        }
    return f"{league}-{ENGINE_REVISION}-{_config_hash(DEFAULT_CONFIG)}"
