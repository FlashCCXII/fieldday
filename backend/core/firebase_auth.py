# core/firebase_auth.py
#
# Verifying Firebase ID tokens.
#
# WHY THIS WAS REWRITTEN (Sept 2026 audit, section 0.1)
#
# The previous version called firebase_admin.auth.verify_id_token and, when
# that raised for ANY reason, fell back to base64-decoding the JWT payload and
# trusting it. The signature was never checked. A forged token with an
# arbitrary `email` claim was accepted, and because users were matched on
# `email OR firebase_uid`, forging an email was enough to take over an
# existing account and read, settle or delete its bets.
#
# Worse, the Admin SDK was initialised with a project id and no credential, and
# verify_id_token raised "default credentials were not found" - so on a host
# with no service account (Render) EVERY real token was probably failing
# verification and getting in through the fallback. The fallback wasn't an edge
# case; it was very likely the whole of production auth.
#
# Hence the order of this fix: make real verification work first, THEN delete
# the fallback. Deleting it alone would have locked every user out.
#
# HOW IT VERIFIES NOW
#
# Firebase ID tokens are RS256 JWTs signed by Google. Verifying one needs only
# Google's PUBLIC signing certificates, published at CERTS_URL - no service
# account, no credential, nothing secret. Per Firebase's documented rules
# (https://firebase.google.com/docs/auth/admin/verify-id-tokens#verify_id_tokens_using_a_third-party_jwt_library)
# a token is valid only if ALL of these hold:
#
#     signature   verifies against the cert named by the header's `kid`
#     alg         RS256
#     aud         == our project id
#     iss         == https://securetoken.google.com/<project id>
#     exp / iat   in the future / in the past (small clock-skew allowance)
#     sub         non-empty - this IS the user's uid
#     auth_time   in the past
#
# Anything else is a 401. There is no fallback, and if Google's certificates
# can't be fetched the answer is 503 ("try again"), never "let them in".

import os
import re
import threading
import time
from typing import Optional

import requests
from fastapi import HTTPException, status
from google.auth import exceptions as google_exceptions
from google.auth import jwt as google_jwt

PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "fieldday-sports")
ISSUER = f"https://securetoken.google.com/{PROJECT_ID}"
CERTS_URL = (
    "https://www.googleapis.com/robot/v1/metadata/x509/"
    "securetoken@system.gserviceaccount.com"
)
CLOCK_SKEW_SECONDS = 10


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


class _CertCache:
    """
    Google's public signing certs, cached for as long as Google says.

    The response carries `Cache-Control: max-age=...` (typically hours). Fetching
    on every request would add a network round trip to every authenticated call
    and make auth depend on googleapis being fast; caching for the advertised
    lifetime is what Firebase's own SDKs do.
    """

    def __init__(self):
        self._certs: Optional[dict] = None
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def get(self) -> dict:
        now = time.time()
        if self._certs is not None and now < self._expires_at:
            return self._certs
        with self._lock:
            if self._certs is not None and time.time() < self._expires_at:
                return self._certs
            response = requests.get(CERTS_URL, timeout=5)
            response.raise_for_status()
            certs = response.json()
            if not isinstance(certs, dict) or not certs:
                raise ValueError("Google returned no signing certificates")
            match = re.search(r"max-age=(\d+)", response.headers.get("Cache-Control", ""))
            max_age = int(match.group(1)) if match else 3600
            self._certs = certs
            self._expires_at = time.time() + max_age
            return certs

    def clear(self):
        with self._lock:
            self._certs = None
            self._expires_at = 0.0


_cert_cache = _CertCache()


def _load_certs() -> dict:
    """Indirection so tests can supply their own signing certs."""
    return _cert_cache.get()


def verify_id_token(token: str, certs: Optional[dict] = None) -> dict:
    """
    Verify a Firebase ID token and return its claims.

    Raises:
        HTTPException(401) for any token that is not a genuine, current token
            issued for this project.
        HTTPException(503) if Google's signing certificates cannot be fetched.
            Deliberately NOT a 401 and NEVER a pass: "we couldn't check" is
            neither "invalid" nor "valid".
    """
    if not token or token.count(".") != 2:
        raise _unauthorized("Malformed token")

    # Reject anything that isn't RS256 before any network activity. This is
    # what stops an `alg: none` token dead, and it means a flood of junk
    # tokens can't be used to hammer Google's cert endpoint.
    try:
        header = google_jwt.decode_header(token)
    except Exception:
        raise _unauthorized("Malformed token header")
    if header.get("alg") != "RS256" or not header.get("kid"):
        raise _unauthorized("Token is not signed with RS256")

    if certs is None:
        try:
            certs = _load_certs()
        except Exception as exc:  # network, DNS, non-200, bad JSON
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Could not reach Google to verify sign-in. Try again shortly.",
            ) from exc

    if header["kid"] not in certs:
        # An unknown kid is either forged or signed with a key Google has since
        # rotated out. Either way it cannot be verified, so it is not valid.
        raise _unauthorized("Token signed with an unknown key")

    try:
        claims = google_jwt.decode(
            token,
            certs={header["kid"]: certs[header["kid"]]},
            audience=PROJECT_ID,
            clock_skew_in_seconds=CLOCK_SKEW_SECONDS,
        )
    except (ValueError, google_exceptions.GoogleAuthError) as exc:
        # Bad signature, wrong audience, expired, issued in the future.
        raise _unauthorized(f"Invalid token: {exc}") from exc

    if claims.get("iss") != ISSUER:
        raise _unauthorized("Token was not issued for this project")
    uid = claims.get("sub")
    if not isinstance(uid, str) or not uid or len(uid) > 128:
        raise _unauthorized("Token has no subject")
    auth_time = claims.get("auth_time")
    if auth_time is not None and auth_time > time.time() + CLOCK_SKEW_SECONDS:
        raise _unauthorized("Token authentication time is in the future")

    return claims


class FirebaseAuthService:
    """Kept as a class so existing call sites in main.py don't change."""

    @staticmethod
    def get_user_from_token(token: str) -> dict:
        claims = verify_id_token(token)
        return {
            # `sub` is the uid. The old code read `uid`, a key the Admin SDK
            # adds to its OWN output - a raw token doesn't carry it.
            "firebase_uid": claims["sub"],
            "uid": claims["sub"],
            "email": claims.get("email"),
            "email_verified": bool(claims.get("email_verified", False)),
            "name": claims.get("name"),
        }

    @staticmethod
    def create_or_get_user(user_data: dict, db_session):
        """
        Find the user this VERIFIED token belongs to, creating one if needed.

        Identity is the Firebase uid. It used to be `email OR uid`, which is
        what turned the forged-token bug into account takeover: any token
        naming someone's email was handed their account.

        Email is used for exactly one thing: adopting a LEGACY row, one whose
        firebase_uid is NULL, the first time its owner signs in after this fix.

        Why legacy rows exist at all: the old code stored
        `decoded_token.get("uid")`, and a raw ID token has no `uid` claim
        (that key is added by the Admin SDK, which was failing). Users created
        through the fallback therefore have firebase_uid = NULL. Refusing to
        adopt them would lock every existing user out of their bet history.

        Why adopting by email is safe here, even for unverified email/password
        accounts: the token is now cryptographically verified, and Firebase's
        default "one account per email address" setting makes an email unique
        within the project. Only the Firebase account that owns this address
        can present a valid token claiming it. Adoption happens once. After
        that the row is bound to a uid, and a different uid naming the same
        email gets a 409, not the account.

        Residual risk, stated plainly: if that Firebase setting is ever
        switched to allow multiple accounts per email, this adoption step
        would need `email_verified` as well.
        """
        from core.models import User

        uid = user_data["firebase_uid"]
        email = user_data.get("email")

        user = db_session.query(User).filter(User.firebase_uid == uid).first()
        if user:
            return user

        if email:
            by_email = db_session.query(User).filter(User.email == email).first()
            if by_email is not None:
                if by_email.firebase_uid is None:
                    by_email.firebase_uid = uid
                    db_session.commit()
                    return by_email
                # Already bound to a DIFFERENT Firebase account. Refuse rather
                # than guess which person this is.
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email is already linked to a different sign-in. "
                           "Sign in with the original method.",
                )

        if not email:
            # users.email is NOT NULL. Phone/anonymous sign-in isn't offered,
            # so this only happens with a malformed token.
            raise _unauthorized("Token has no email")

        user = User(email=email, firebase_uid=uid, hashed_password="firebase_user")
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user
