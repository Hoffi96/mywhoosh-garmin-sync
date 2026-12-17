from pathlib import Path
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.auth import require_admin, require_user
from app.database import get_db
from app.models import User, UserCredential
from app.security import (
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)

router = APIRouter()

templates = Jinja2Templates(
    directory=str(Path(__file__).parent / "templates")
)

MIN_PASSWORD_LENGTH = 8


def _get_or_create_credentials(db: Session, user: User) -> UserCredential:
    credentials = (
        db.query(UserCredential)
        .filter(UserCredential.user_id == user.id)
        .first()
    )

    if not credentials:
        credentials = UserCredential(user_id=user.id)
        db.add(credentials)
        db.commit()
        db.refresh(credentials)

    return credentials


def _credentials_redirect(key: str, value: str) -> RedirectResponse:
    return RedirectResponse(f"/credentials?{key}={value}", status_code=303)


def _validate_email(db: Session, email: str, user_id: int) -> str | None:
    """Gibt einen Fehlercode zurück oder None, wenn die Adresse gültig ist."""
    if "@" not in email or len(email) > 255:
        return "account-email-invalid"

    existing = (
        db.query(User)
        .filter(User.email == email, User.id != user_id)
        .first()
    )

    if existing:
        return "account-email-taken"

    return None


@router.get("/credentials")
def credentials_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    credentials = _get_or_create_credentials(db, current_user)

    return templates.TemplateResponse(
        "credentials.html",
        {
            "request": request,
            "title": "Zugangsdaten",
            "current_user": current_user,
            "impersonated": getattr(current_user, "impersonated_by", None) is not None,
            "min_password_length": MIN_PASSWORD_LENGTH,
            "mywhoosh_email": credentials.mywhoosh_email or "",
            "garmin_email": credentials.garmin_email or "",
            "has_mywhoosh": credentials.has_mywhoosh_credentials,
            "has_garmin": credentials.has_garmin_credentials,
        },
    )


@router.post("/account/email")
def change_own_email(
    email: str = Form(...),
    current_password: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    if getattr(current_user, "impersonated_by", None) is not None:
        return _credentials_redirect("error", "account-impersonation")

    if not verify_password(current_password, current_user.password_hash):
        return _credentials_redirect("error", "account-wrong-password")

    email = email.strip().lower()
    error = _validate_email(db, email, current_user.id)

    if error:
        return _credentials_redirect("error", error)

    current_user.email = email
    db.commit()

    return _credentials_redirect("saved", "account-email")


@router.post("/account/password")
def change_own_password(
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    if getattr(current_user, "impersonated_by", None) is not None:
        return _credentials_redirect("error", "account-impersonation")

    if not verify_password(current_password, current_user.password_hash):
        return _credentials_redirect("error", "account-wrong-password")

    if len(new_password) < MIN_PASSWORD_LENGTH:
        return _credentials_redirect("error", "account-password-short")

    if new_password != confirm_password:
        return _credentials_redirect("error", "account-password-mismatch")

    current_user.password_hash = hash_password(new_password)
    db.commit()

    return _credentials_redirect("saved", "account-password")


@router.post("/admin/users/{user_id}/email")
def admin_change_email(
    user_id: int,
    email: str = Form(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    def back(message: str | None = None, error: str | None = None):
        param = (
            f"message={quote_plus(message)}"
            if message
            else f"error={quote_plus(error or '')}"
        )
        return RedirectResponse(f"/admin/users?{param}", status_code=303)

    user = db.get(User, user_id)

    if not user:
        return back(error="Benutzer nicht gefunden.")

    email = email.strip().lower()
    error = _validate_email(db, email, user.id)

    if error == "account-email-invalid":
        return back(error="Bitte eine gültige E-Mail-Adresse angeben.")

    if error == "account-email-taken":
        return back(error="Diese E-Mail-Adresse ist bereits vergeben.")

    user.email = email
    db.commit()

    return back(message=f"E-Mail wurde auf {email} geändert.")


@router.post("/credentials/mywhoosh")
def save_mywhoosh_credentials(
    email: str = Form(...),
    password: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    credentials = _get_or_create_credentials(db, current_user)
    email = email.strip()

    if not email:
        return RedirectResponse(
            "/credentials?error=mywhoosh-email-required",
            status_code=303,
        )

    credentials.mywhoosh_email = encrypt_secret(email)

    if password:
        credentials.mywhoosh_password = encrypt_secret(password)

    db.commit()

    return RedirectResponse("/credentials?saved=mywhoosh", status_code=303)


@router.post("/credentials/garmin")
def save_garmin_credentials(
    email: str = Form(...),
    password: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    credentials = _get_or_create_credentials(db, current_user)
    email = email.strip()

    if not email:
        return RedirectResponse(
            "/credentials?error=garmin-email-required",
            status_code=303,
        )

    credentials.garmin_email = encrypt_secret(email)

    if password:
        credentials.garmin_password = encrypt_secret(password)

    db.commit()

    return RedirectResponse("/credentials?saved=garmin", status_code=303)


@router.post("/credentials/mywhoosh/delete")
def delete_mywhoosh_credentials(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    credentials = _get_or_create_credentials(db, current_user)
    credentials.mywhoosh_email = None
    credentials.mywhoosh_password = None
    db.commit()

    return RedirectResponse("/credentials?deleted=mywhoosh", status_code=303)


@router.post("/credentials/garmin/delete")
def delete_garmin_credentials(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    credentials = _get_or_create_credentials(db, current_user)
    credentials.garmin_email = None
    credentials.garmin_password = None
    db.commit()

    return RedirectResponse("/credentials?deleted=garmin", status_code=303)


def get_mywhoosh_credentials(db: Session, user: User) -> tuple[str, str]:
    credentials = (
        db.query(UserCredential)
        .filter(UserCredential.user_id == user.id)
        .first()
    )

    if not credentials or not credentials.has_mywhoosh_credentials:
        raise RuntimeError(
            "Keine MyWhoosh-Zugangsdaten hinterlegt. "
            "Bitte unter Zugangsdaten eintragen."
        )

    email = decrypt_secret(credentials.mywhoosh_email)
    password = decrypt_secret(credentials.mywhoosh_password)

    if not email or not password:
        raise RuntimeError("MyWhoosh-Zugangsdaten sind unvollständig.")

    return email, password


def get_garmin_credentials(db: Session, user: User) -> tuple[str, str]:
    credentials = (
        db.query(UserCredential)
        .filter(UserCredential.user_id == user.id)
        .first()
    )

    if not credentials or not credentials.has_garmin_credentials:
        raise RuntimeError(
            "Keine Garmin-Zugangsdaten hinterlegt. "
            "Bitte unter Zugangsdaten eintragen."
        )

    email = decrypt_secret(credentials.garmin_email)
    password = decrypt_secret(credentials.garmin_password)

    if not email or not password:
        raise RuntimeError("Garmin-Zugangsdaten sind unvollständig.")

    return email, password
