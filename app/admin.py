from pathlib import Path
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.auth import IMPERSONATION_COOKIE_NAME, create_session_token, require_admin
from app.config import (
    APP_TITLE,
    SESSION_COOKIE_SAMESITE,
    SESSION_COOKIE_SECURE,
    SESSION_MAX_AGE_SECONDS,
)
from app.database import get_db
from app.models import User
from app.security import hash_password

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

MIN_PASSWORD_LENGTH = 8
VALID_ROLES = {"admin", "user"}


def _back(message: str | None = None, error: str | None = None) -> RedirectResponse:
    params = []
    if message:
        params.append(f"message={quote_plus(message)}")
    if error:
        params.append(f"error={quote_plus(error)}")

    url = "/admin/users"
    if params:
        url += "?" + "&".join(params)

    return RedirectResponse(url, status_code=303)


def _active_admin_count(db: Session) -> int:
    return (
        db.query(User)
        .filter(User.role == "admin", User.is_active.is_(True))
        .count()
    )


@router.get("/users", response_class=HTMLResponse)
def users_page(
    request: Request,
    message: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    users = db.query(User).order_by(User.created_at.asc(), User.id.asc()).all()

    return templates.TemplateResponse(
        "admin_users.html",
        {
            "request": request,
            "title": APP_TITLE,
            "users": users,
            "current_user": current_user,
            "message": message,
            "error": error,
            "min_password_length": MIN_PASSWORD_LENGTH,
        },
    )


@router.post("/users")
def create_user(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    email: str = Form(...),
    password: str = Form(...),
    role: str = Form("user"),
):
    email = email.strip().lower()

    if "@" not in email or len(email) > 255:
        return _back(error="Bitte eine gültige E-Mail-Adresse angeben.")

    if len(password) < MIN_PASSWORD_LENGTH:
        return _back(error=f"Das Passwort muss mindestens {MIN_PASSWORD_LENGTH} Zeichen lang sein.")

    if role not in VALID_ROLES:
        return _back(error="Ungültige Rolle.")

    if db.query(User).filter(User.email == email).first():
        return _back(error="Diese E-Mail-Adresse ist bereits vergeben.")

    db.add(
        User(
            email=email,
            password_hash=hash_password(password),
            role=role,
            is_active=True,
        )
    )
    db.commit()

    return _back(message=f"Benutzer {email} wurde angelegt.")


@router.post("/users/{user_id}/toggle")
def toggle_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    user = db.get(User, user_id)

    if not user:
        return _back(error="Benutzer nicht gefunden.")

    if user.id == current_user.id:
        return _back(error="Du kannst dein eigenes Konto nicht deaktivieren.")

    if user.is_active and user.role == "admin" and _active_admin_count(db) <= 1:
        return _back(error="Der letzte aktive Admin kann nicht deaktiviert werden.")

    user.is_active = not user.is_active
    db.commit()

    state = "aktiviert" if user.is_active else "deaktiviert"
    return _back(message=f"Benutzer {user.email} wurde {state}.")


@router.post("/users/{user_id}/role")
def change_role(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    role: str = Form(...),
):
    user = db.get(User, user_id)

    if not user:
        return _back(error="Benutzer nicht gefunden.")

    if role not in VALID_ROLES:
        return _back(error="Ungültige Rolle.")

    if user.id == current_user.id and role != "admin":
        return _back(error="Du kannst dir die Admin-Rolle nicht selbst entziehen.")

    if (
        user.role == "admin"
        and role != "admin"
        and user.is_active
        and _active_admin_count(db) <= 1
    ):
        return _back(error="Der letzte aktive Admin kann nicht herabgestuft werden.")

    user.role = role
    db.commit()

    return _back(message=f"Rolle von {user.email} wurde auf „{role}“ gesetzt.")


@router.post("/users/{user_id}/password")
def reset_password(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
    password: str = Form(...),
):
    user = db.get(User, user_id)

    if not user:
        return _back(error="Benutzer nicht gefunden.")

    if len(password) < MIN_PASSWORD_LENGTH:
        return _back(error=f"Das Passwort muss mindestens {MIN_PASSWORD_LENGTH} Zeichen lang sein.")

    user.password_hash = hash_password(password)
    db.commit()

    return _back(message=f"Passwort von {user.email} wurde zurückgesetzt.")


@router.post("/users/{user_id}/impersonate")
def impersonate_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    user = db.get(User, user_id)

    if not user:
        return _back(error="Benutzer nicht gefunden.")

    if user.id == current_user.id:
        return _back(error="Du bist bereits als dieser Benutzer angemeldet.")

    if not user.is_active:
        return _back(error="Deaktivierte Benutzer können nicht übernommen werden.")

    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        key=IMPERSONATION_COOKIE_NAME,
        value=create_session_token(user.id),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=SESSION_COOKIE_SECURE,
        samesite=SESSION_COOKIE_SAMESITE,
    )
    return response


@router.post("/impersonate/stop")
def stop_impersonation(
    current_user: User = Depends(require_admin),
):
    response = RedirectResponse("/admin/users", status_code=303)
    response.delete_cookie(IMPERSONATION_COOKIE_NAME)
    return response
