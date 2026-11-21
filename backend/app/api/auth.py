"""Login, logout, current user, password change."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import auth
from app.api.deps import get_actor
from app.core.config import cookie_secure, get_settings
from app.db.models import Organization, User
from app.db.session import bind_org, get_db
from app.ratelimit import client_ip, limiter
from app.services.documents import Actor, audit

router = APIRouter(prefix="/api/auth")


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    org: str | None = Field(default=None, max_length=80)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


def _me(user: User, org: Organization, role: str, csrf: str) -> dict:
    return {
        "user": {"id": user.id, "name": user.name, "email": user.email},
        "org": {"id": org.id, "name": org.name, "slug": org.slug},
        "role": role,
        "csrf_token": csrf,
    }


@router.post(
    "/login", dependencies=[Depends(limiter("login", get_settings().login_rate_per_min, 60))]
)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        token, csrf, user, membership = auth.login(
            db, body.email, body.password, body.org, client_ip(request)
        )
    except auth.LockedOut as exc:
        raise HTTPException(
            429,
            "Too many failed attempts. Try again later.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from None
    except auth.LoginError as exc:
        raise HTTPException(401, str(exc)) from None
    response.set_cookie(
        auth.COOKIE,
        token,
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
        max_age=get_settings().session_absolute_days * 86400,
        path="/",
    )
    return _me(user, db.get(Organization, membership.org_id), membership.role.value, csrf)


@router.get("/session")
def session_probe(request: Request, db: Session = Depends(get_db)):
    """Like /me, but answers 200 {"signed_in": false} for visitors, so the browser console stays clean."""
    found = auth.authenticate(db, request.cookies.get(auth.COOKIE))
    if found is None:
        return {"signed_in": False}
    bind_org(db, found.membership.org_id)
    return _me(found.user, db.get(Organization, found.membership.org_id), found.membership.role.value, found.session.csrf_token)


@router.get("/me")
def me(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    from app.db.models import AuthSession

    sess = db.get(AuthSession, actor.session_id) if actor.session_id else None
    return _me(
        db.get(User, actor.user_id),
        db.get(Organization, actor.org_id),
        actor.role,
        sess.csrf_token if sess else "",
    )


@router.post("/logout", status_code=204)
def logout(response: Response, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    if actor.session_id:
        auth.revoke(db, actor.session_id)
    audit(db, actor, "auth.logout", "user", actor.user_id)
    db.commit()
    response.delete_cookie(auth.COOKIE, path="/")


@router.post("/password", status_code=204, dependencies=[Depends(limiter("password", 5, 60))])
def change_password(
    body: PasswordIn, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)
):
    try:
        auth.change_password(
            db,
            db.get(User, actor.user_id),
            body.current_password,
            body.new_password,
            actor.session_id,
        )
    except auth.LoginError as exc:
        raise HTTPException(403, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    audit(db, actor, "auth.password_changed", "user", actor.user_id)
    db.commit()
