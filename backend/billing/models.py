"""
Tables behind Field Pass (launch step 10).

    subscriptions        a paid plan from a payment provider (filled by the
                         billing webhook once step 9 picks Stripe or Paddle)
    entitlement_grants   Field Pass given without payment: dev, comp, promo,
                         tester. Kept separate so comped accounts never count
                         as revenue.
    audit_log            every grant, revoke and admin action - who, what, when
"""
from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.sql import func

from database.base import Base

GRANT_SOURCES = ("dev", "comp", "promo", "tester")
# Provider statuses that mean "paid and current". past_due keeps access
# through the provider's retry window (the grace period); canceled-at-period-
# end stays active until current_period_end.
ACTIVE_STATUSES = ("active", "trialing", "past_due")


class Subscription(Base):
    __tablename__ = "subscriptions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    provider = Column(String, nullable=False)                 # "stripe" | "paddle" | ...
    customer_id = Column(String, nullable=True, index=True)
    subscription_id = Column(String, nullable=True, unique=True)
    status = Column(String, nullable=False)                   # the provider's own word
    plan = Column(String, nullable=False, default="field_pass")
    interval = Column(String, nullable=True)                  # "month" | "year"
    current_period_end = Column(DateTime(timezone=True), nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class EntitlementGrant(Base):
    __tablename__ = "entitlement_grants"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    plan = Column(String, nullable=False, default="field_pass")
    source = Column(String, nullable=False)                   # GRANT_SOURCES
    reason = Column(String, nullable=True)
    granted_by = Column(Integer, nullable=True)               # admin's user id; NULL = CLI/bootstrap
    starts_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=True)   # NULL = no end date
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    actor_user_id = Column(Integer, nullable=True)            # NULL = CLI / system
    action = Column(String, nullable=False)                   # "grant", "revoke", ...
    target_user_id = Column(Integer, nullable=True)
    # Snapshot, so the record still reads after the account is deleted.
    target_email = Column(String, nullable=True)
    details = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
