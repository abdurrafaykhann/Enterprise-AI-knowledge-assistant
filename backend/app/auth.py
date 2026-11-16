"""Server-side sessions.

The browser holds an opaque random token in an HttpOnly cookie; only its SHA-256 is stored, so a
database leak does not yield usable sessions. Sessions can be revoked, expire after being idle
and after an absolute lifetime, and carry a per-session CSRF token.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AuditLog, AuthSession, Membership, Organization, User
from app.security import hash_password, verify_password

COOKIE = "atlas_session"
_DUMMY_HASH = hash_password("not-a-real-password")  # equalises timing for unknown emails


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Authenticated:
    session: AuthSession
    user: User
    membership: Membership


class LoginError(Exception):
    """Same message for every failure so accounts cannot be enumerated."""


class LockedOut(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after


def _recent_failures(db: Session, email: str) -> list[datetime]:
    window = _now() - timedelta(minutes=get_settings().login_window_minutes)
    rows = db.execute(
        select(AuditLog.created_at).where(
            AuditLog.action == "auth.login_failed",
            AuditLog.target_id == email,
            AuditLog.created_at > window,
        )
    ).scalars()
    return sorted(rows)


def login(db: Session, email: str, password: str, org_slug: str | None, ip: str | None):
    email = email.strip().lower()
    failures = _recent_failures(db, email)
    s = get_settings()
    if len(failures) >= s.login_max_failures:
        retry = int(
            (failures[0] + timedelta(minutes=s.login_window_minutes) - _now()).total_seconds()
        )
        raise LockedOut(max(retry, 1))

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    ok = verify_password(user.password_hash if user else _DUMMY_HASH, password)
    membership = None
    if ok and user and user.is_active:
        stmt = select(Membership).where(Membership.user_id == user.id)
        if org_slug:
            stmt = stmt.join(Organization, Organization.id == Membership.org_id).where(
                Organization.slug == org_slug
            )
        membership = db.execute(stmt.order_by(Membership.created_at)).scalars().first()
    if not (ok and user and user.is_active and membership):
        db.add(AuditLog(action="auth.login_failed", target_type="user", target_id=email, ip=ip))
        db.commit()
        raise LoginError("Incorrect email or password.")

    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    now = _now()
    db.add(
        AuthSession(
            user_id=user.id,
            org_id=membership.org_id,
            token_hash=_hash(token),
            csrf_token=csrf,
            expires_at=now + timedelta(days=s.session_absolute_days),
        )
    )
    db.add(
        AuditLog(
            org_id=membership.org_id,
            actor_id=user.id,
            action="auth.login",
            target_type="user",
            target_id=str(user.id),
            ip=ip,
        )
    )
    db.commit()
    return token, csrf, user, membership


def authenticate(db: Session, token: str | None) -> Authenticated | None:
    if not token:
        return None
    sess = db.execute(
        select(AuthSession).where(AuthSession.token_hash == _hash(token))
    ).scalar_one_or_none()
    if sess is None or sess.revoked_at is not None:
        return None
    now = _now()
    idle = timedelta(hours=get_settings().session_idle_hours)
    if sess.expires_at <= now or sess.last_seen_at + idle <= now:
        return None
    user = db.get(User, sess.user_id)
    membership = db.execute(
        select(Membership).where(
            Membership.user_id == sess.user_id, Membership.org_id == sess.org_id
        )
    ).scalar_one_or_none()
    if user is None or not user.is_active or membership is None:
        return None  # deactivated user or removed from the org: session dies immediately
    if now - sess.last_seen_at > timedelta(minutes=1):
        sess.last_seen_at = now
        db.commit()
    return Authenticated(sess, user, membership)


def revoke(db: Session, session_id: uuid.UUID) -> None:
    db.execute(update(AuthSession).where(AuthSession.id == session_id).values(revoked_at=_now()))
    db.commit()


def change_password(db: Session, user: User, current: str, new: str, keep: uuid.UUID) -> None:
    if not verify_password(user.password_hash, current):
        raise LoginError("The current password is incorrect.")
    if len(new) < get_settings().min_password_length:
        raise ValueError(
            f"The new password must be at least {get_settings().min_password_length} characters."
        )
    user.password_hash = hash_password(new)
    db.execute(  # sign out every other device
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id, AuthSession.id != keep, AuthSession.revoked_at.is_(None)
        )
        .values(revoked_at=_now())
    )
    db.commit()
