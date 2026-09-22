"""
Firebase token verification and user matching.

Background (Sept 2026 audit, section 0.1): the old verifier fell back to
base64-decoding the JWT payload WITHOUT checking the signature whenever the
Admin SDK raised - and on a host with no service account it always raised.
An unsigned token naming any email was accepted, and users were matched on
`email OR uid`, so a forged email claim took over the account.

These tests use REAL cryptography: a locally generated RSA key and self-signed
certificate stand in for Google's, and tokens are signed exactly as Google
signs them (RS256, `kid` header). Only the certificate *source* is swapped -
the verification code path is the production one.

What must hold:
  1. a correctly signed, current token for this project is ACCEPTED - the
     test that stops this fix from locking every user out;
  2. every forgery is REJECTED with 401: unsigned (alg none), wrong key,
     unknown kid, wrong audience, wrong issuer, expired, no subject, junk;
  3. failing to fetch Google's certs is a 503, never a pass and never a 401;
  4. identity is the uid - a forged or foreign email can't reach someone
     else's account, while legacy rows (NULL uid) are adopted exactly once;
  5. /debug/auth no longer exists.
"""
import base64
import datetime
import json
import os
import sys
import time
import types

os.environ["DATABASE_URL"] = "sqlite://"
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.modules.setdefault("nfl_data_py", types.ModuleType("nfl_data_py"))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from google.auth import crypt, jwt  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import core.firebase_auth as fa  # noqa: E402
from core.models import User  # noqa: E402
from database.base import Base  # noqa: E402

PASS, FAIL = [], []


def check(name, got, want):
    (PASS if got == want else FAIL).append((name, got, want))


# --- A stand-in for Google's signing key --------------------------------------

def make_key(kid):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    pem_key = key.private_bytes(serialization.Encoding.PEM,
                                serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    pem_cert = cert.public_bytes(serialization.Encoding.PEM).decode()
    return crypt.RSASigner.from_string(pem_key, key_id=kid), pem_cert


GOOGLE_SIGNER, GOOGLE_CERT = make_key("google-kid-1")
ATTACKER_SIGNER, _ = make_key("google-kid-1")   # same kid, different key
CERTS = {"google-kid-1": GOOGLE_CERT}

# Point the production verifier at our stand-in certs.
fa._load_certs = lambda: CERTS


def claims(**overrides):
    now = int(time.time())
    base = {
        "iss": fa.ISSUER, "aud": fa.PROJECT_ID, "sub": "uid-daniel",
        "iat": now - 10, "exp": now + 3600, "auth_time": now - 60,
        "email": "daniel@example.com", "email_verified": False,
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


def sign(payload, signer=GOOGLE_SIGNER):
    return jwt.encode(signer, payload).decode()


def outcome(token):
    """'ok:<uid>' on acceptance, else the HTTP status code."""
    try:
        return "ok:" + fa.verify_id_token(token)["sub"]
    except HTTPException as e:
        return e.status_code


# --- 1. The genuine article ---------------------------------------------------
print("1. genuine token")
check("a correctly signed current token is ACCEPTED",
      outcome(sign(claims())), "ok:uid-daniel")
user = fa.FirebaseAuthService.get_user_from_token(sign(claims()))
check("uid comes from `sub` (raw tokens carry no `uid` claim)",
      user["firebase_uid"], "uid-daniel")

# --- 2. Forgeries -------------------------------------------------------------
print("2. forgeries")
b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
unsigned = ".".join([b64({"alg": "none"}), b64(claims()), "x"])
check("the exact forgery that worked before: alg none, junk signature",
      outcome(unsigned), 401)
check("RS256 header but no signature",
      outcome(".".join([b64({"alg": "RS256", "kid": "google-kid-1"}), b64(claims()), ""])), 401)
check("signed by a DIFFERENT key claiming Google's kid",
      outcome(sign(claims(), ATTACKER_SIGNER)), 401)
unknown_signer, _ = make_key("not-a-google-kid")
check("unknown kid", outcome(sign(claims(), unknown_signer)), 401)
check("another project's audience", outcome(sign(claims(aud="some-other-project"))), 401)
check("another issuer", outcome(sign(claims(iss="https://securetoken.google.com/evil"))), 401)
check("expired", outcome(sign(claims(exp=int(time.time()) - 3600,
                                     iat=int(time.time()) - 7200))), 401)
check("no subject", outcome(sign(claims(sub=None))), 401)
check("empty subject", outcome(sign(claims(sub=""))), 401)
check("auth_time in the future",
      outcome(sign(claims(auth_time=int(time.time()) + 3600))), 401)
check("junk string", outcome("not.a.token"), 401)
check("empty string", outcome(""), 401)

# --- 3. Cert fetch failure is a 503, never a pass ----------------------------
print("3. Google unreachable")


def _down():
    raise ConnectionError("googleapis unreachable")


fa._load_certs = _down
check("cert fetch failure -> 503 for a GENUINE token", outcome(sign(claims())), 503)
check("...and an alg-none forgery is still rejected before any fetch",
      outcome(unsigned), 401)
fa._load_certs = lambda: CERTS

# --- 4. Identity is the uid --------------------------------------------------
print("4. user matching")
engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
db = sessionmaker(bind=engine)()

# A legacy row, as the old fallback created them: uid never stored.
db.add(User(email="daniel@example.com", firebase_uid=None, hashed_password="firebase_user"))
db.commit()

me = {"firebase_uid": "uid-daniel", "email": "daniel@example.com", "email_verified": False}
u1 = fa.FirebaseAuthService.create_or_get_user(me, db)
check("legacy row adopted on first sign-in (unverified email/password user)",
      (u1.email, u1.firebase_uid), ("daniel@example.com", "uid-daniel"))
check("no duplicate user created", db.query(User).count(), 1)

u2 = fa.FirebaseAuthService.create_or_get_user(me, db)
check("second sign-in finds the same row by uid", u2.id, u1.id)

attacker = {"firebase_uid": "uid-attacker", "email": "daniel@example.com",
            "email_verified": True}
try:
    fa.FirebaseAuthService.create_or_get_user(attacker, db)
    check("a different uid naming the same email is REFUSED", "accepted", 409)
except HTTPException as e:
    check("a different uid naming the same email is REFUSED", e.status_code, 409)

# The same person with a changed email keeps their account - uid is identity.
moved = {"firebase_uid": "uid-daniel", "email": "new@example.com", "email_verified": True}
check("uid match wins even if the email claim changed",
      fa.FirebaseAuthService.create_or_get_user(moved, db).id, u1.id)

new = {"firebase_uid": "uid-new", "email": "new-person@example.com", "email_verified": True}
u3 = fa.FirebaseAuthService.create_or_get_user(new, db)
check("a genuinely new user is created", (u3.firebase_uid, db.query(User).count()), ("uid-new", 2))

# --- 5. The debug endpoint is gone ------------------------------------------
print("5. routes")
import main  # noqa: E402

paths = {getattr(r, "path", None) for r in main.app.routes}
check("/debug/auth route removed", "/debug/auth" in paths, False)

print(f"\n{'=' * 60}")
for name, got, want in FAIL:
    print(f"FAIL  {name}\n        got {got!r}, want {want!r}")
print(f"{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
