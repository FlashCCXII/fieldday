"""
Per-user display settings, stored on the user so they follow him across
devices (items 23d, 23e, 23k).

    default_picks_view  "calendar" (default) | "list"   - My Picks opens on this;
                        the on-page toggle writes the same value (one concept,
                        not a separate "default" and "current")
    dev_mode            bool - admins only (billing/entitlements.is_admin):
                        technical views like the Past Weeks scorecard

Unknown keys and bad values are refused, not stored.
"""
from fastapi import HTTPException

DEFAULTS = {"default_picks_view": "calendar", "dev_mode": False}
CHOICES = {"default_picks_view": ("calendar", "list")}


def get(user) -> dict:
    from billing.entitlements import is_admin
    stored = dict(getattr(user, "settings", None) or {})
    out = {k: stored.get(k, v) for k, v in DEFAULTS.items()}
    admin = is_admin(user)
    out["dev_mode"] = bool(out["dev_mode"]) and admin   # revoked admin: off
    out["can_use_dev_mode"] = admin
    return out


def update(db, user, patch: dict) -> dict:
    from billing.entitlements import is_admin
    current = dict(getattr(user, "settings", None) or {})
    for key, value in (patch or {}).items():
        if key not in DEFAULTS:
            raise HTTPException(400, f"Unknown setting '{key}'.")
        if key in CHOICES and value not in CHOICES[key]:
            raise HTTPException(400, f"'{key}' must be one of {', '.join(CHOICES[key])}.")
        if key == "dev_mode":
            if not isinstance(value, bool):
                raise HTTPException(400, "'dev_mode' must be true or false.")
            if value and not is_admin(user):
                raise HTTPException(403, "Dev mode is for admins.")
        current[key] = value
    user.settings = current
    db.commit()
    return get(user)
