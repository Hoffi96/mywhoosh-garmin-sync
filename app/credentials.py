from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.auth import require_user
from app.database import get_db
from app.models import User, UserCredential
from app.security import decrypt_secret, encrypt_secret

router = APIRouter()

templates = Jinja2Templates(
    directory=str(Path(__file__).parent / "templates")
)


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
            "mywhoosh_email": credentials.mywhoosh_email or "",
            "garmin_email": credentials.garmin_email or "",
            "has_mywhoosh": credentials.has_mywhoosh_credentials,
            "has_garmin": credentials.has_garmin_credentials,
        },
    )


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
