import base64
import hashlib
import hmac
import json
import time

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import (
    SECRET_KEY,
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
)
from app.database import get_db
from app.models import User

IMPERSONATION_COOKIE_NAME = "mywhoosh_impersonate"


def _sign(payload: bytes) -> str:
    return hmac.new(
        SECRET_KEY.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()


def create_session_token(user_id: int) -> str:
    payload = json.dumps(
        {
            "user_id": user_id,
            "exp": int(time.time()) + SESSION_MAX_AGE_SECONDS,
        },
        separators=(",", ":"),
    ).encode("utf-8")

    encoded_payload = base64.urlsafe_b64encode(payload).decode("utf-8").rstrip("=")
    return f"{encoded_payload}.{_sign(payload)}"


def verify_session_token(token: str) -> int | None:
    try:
        encoded_payload, signature = token.split(".", 1)
        padding = "=" * (-len(encoded_payload) % 4)
        payload = base64.urlsafe_b64decode(encoded_payload + padding)

        if not hmac.compare_digest(_sign(payload), signature):
            return None

        data = json.loads(payload)

        if int(data.get("exp", 0)) < int(time.time()):
            return None

        return int(data["user_id"])
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def get_real_user(
    request: Request,
    db: Session,
) -> User | None:
    """Der tatsächlich angemeldete Benutzer (ohne Impersonation)."""
    token = request.cookies.get(SESSION_COOKIE_NAME)

    if not token:
        return None

    user_id = verify_session_token(token)

    if user_id is None:
        return None

    user = db.get(User, user_id)

    if not user or not user.is_active:
        return None

    return user


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    """Effektiver Benutzer: bei aktiver Impersonation der Zielbenutzer."""
    real_user = get_real_user(request, db)

    if not real_user or real_user.role != "admin":
        return real_user

    token = request.cookies.get(IMPERSONATION_COOKIE_NAME)

    if not token:
        return real_user

    target_id = verify_session_token(token)

    if target_id is None or target_id == real_user.id:
        return real_user

    target = db.get(User, target_id)

    if not target or not target.is_active:
        return real_user

    target.impersonated_by = real_user
    return target


def require_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    user = get_current_user(request, db)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Nicht angemeldet.",
        )

    return user


def require_admin(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Prüft immer den echten Benutzer, auch während einer Impersonation."""
    user = get_real_user(request, db)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Nicht angemeldet.",
        )

    if user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Keine Berechtigung für diese Aktion.",
        )

    return user
