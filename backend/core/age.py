"""
Minimum age for an account (launch step 5).

Field Day takes no wagers, so no law sets a betting age here; 18 is the age
to agree to the terms and to pay for a subscription, and it matches the DFS
apps most users play (18+ in most states). Browsing needs no account and no
confirmation. The frontend's copy reads MIN_AGE from /me/profile, except
the sign-up form, which shows frontend/src/config/age.js - keep the two equal.

It's a self-attestation, recorded with its time (User.age_confirmed_at): the
same standard DFS sign-ups start with, not identity verification.
"""
from datetime import datetime, timezone

from fastapi import HTTPException

MIN_AGE = 18
REQUIRED = f"Confirm you're {MIN_AGE} or older to save picks."


def confirmed(user) -> bool:
    return bool(user is not None and user.age_confirmed_at)


def require(user) -> None:
    """Account features that record activity need the confirmation first."""
    if not confirmed(user):
        raise HTTPException(status_code=403, detail=REQUIRED)


def confirm(db, user) -> None:
    """Record the confirmation once; repeating it keeps the first time."""
    if not user.age_confirmed_at:
        user.age_confirmed_at = datetime.now(timezone.utc)
        db.commit()
