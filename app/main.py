import logging
import threading
from pathlib import Path

from fastapi import (
    Depends,
    FastAPI,
    Form,
    HTTPException,
    Request,
    Response,
)
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import progress
from app.admin import router as admin_router
from app.auth import (
    IMPERSONATION_COOKIE_NAME,
    create_session_token,
    get_current_user,
    require_admin,
    require_user,
)
from app.config import (
    APP_TITLE,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_SAMESITE,
    SESSION_COOKIE_SECURE,
    SESSION_MAX_AGE_SECONDS,
    SYNC_INTERVAL_MINUTES,
)
from app.credentials import router as credentials_router
from app.database import SessionLocal, get_db, init_db
from app.models import Activity, User
from app.security import verify_password
from app.sync_service import (
    refresh_activities,
    refresh_user_activities,
    resync_all,
    sync_activity,
    sync_pending,
)
from app.mywhoosh import MyWhooshSessionConflictError
from app.scheduler import start_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)

app = FastAPI(title=APP_TITLE)
app.include_router(admin_router)
app.include_router(credentials_router)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


@app.on_event("startup")
def startup():
    init_db()
    start_scheduler()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/login", response_class=HTMLResponse)
def login_page(
    request: Request,
    error: str | None = None,
    current_user: User | None = Depends(get_current_user),
):
    if current_user:
        return RedirectResponse("/", status_code=303)

    return templates.TemplateResponse(
        "login.html",
        {
            "request": request,
            "title": APP_TITLE,
            "error": error,
        },
    )


@app.post("/login")
def login(
    db: Session = Depends(get_db),
    email: str = Form(...),
    password: str = Form(...),
):
    user = (
        db.query(User)
        .filter(User.email == email.strip().lower())
        .first()
    )

    if not user or not user.is_active or not verify_password(password, user.password_hash):
        return RedirectResponse("/login?error=1", status_code=303)

    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(IMPERSONATION_COOKIE_NAME)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(user.id),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=SESSION_COOKIE_SECURE,
        samesite=SESSION_COOKIE_SAMESITE,
    )
    return response


@app.post("/logout")
def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE_NAME)
    response.delete_cookie(IMPERSONATION_COOKIE_NAME)
    return response


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user),
):
    if not current_user:
        return RedirectResponse("/login", status_code=303)

    activities = (
        db.query(Activity)
        .filter(Activity.user_id == current_user.id)
        .order_by(Activity.start_time.desc().nullslast(), Activity.id.desc())
        .all()
    )

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "activities": activities,
            "title": APP_TITLE,
            "current_user": current_user,
            "impersonator": getattr(current_user, "impersonated_by", None),
            "sync_interval_minutes": SYNC_INTERVAL_MINUTES,
        },
    )


@app.post("/refresh-my")
def refresh_my(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    try:
        created, updated = refresh_user_activities(db, current_user)
        return {"status": "ok", "created": created, "updated": updated}
    except MyWhooshSessionConflictError as exc:
        logger.warning(
            "MyWhoosh-Sitzungskonflikt für Benutzer %s: %s",
            current_user.email,
            exc,
        )
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        logger.exception("Aktualisierung für Benutzer %s fehlgeschlagen", current_user.email)
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/refresh")
def refresh(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    try:
        created, updated = refresh_activities(db)
        return {"status": "ok", "created": created, "updated": updated}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/sync/{activity_id}")
def sync_single(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    activity = db.get(Activity, activity_id)

    if not activity or activity.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Aktivität nicht gefunden.")

    try:
        activity = sync_activity(db, activity_id)
        return {
            "status": "ok",
            "activity_id": activity.id,
            "sync_status": activity.sync_status,
            "error": activity.sync_error,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/resync/{activity_id}")
def resync_single(
    activity_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    activity = db.get(Activity, activity_id)

    if not activity or activity.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Aktivität nicht gefunden.")

    activity.sync_status = "pending"
    activity.sync_error = None
    db.commit()

    activity = sync_activity(db, activity_id)
    return {
        "status": "ok",
        "sync_status": activity.sync_status,
        "error": activity.sync_error,
    }


def _run_sync_all():
    db = SessionLocal()
    try:
        sync_pending(db, progress=progress)
        progress.finish()
    except Exception as exc:
        logger.exception("Gesamter Sync fehlgeschlagen")
        progress.finish(str(exc)[:500])
    finally:
        db.close()


@app.post("/sync-all")
def sync_all(current_user: User = Depends(require_admin)):
    if not progress.try_start():
        raise HTTPException(status_code=409, detail="Ein Sync läuft bereits.")

    threading.Thread(target=_run_sync_all, daemon=True).start()
    return {"status": "started"}


def _run_sync_user(user_id: int):
    db = SessionLocal()
    try:
        sync_pending(db, progress=progress, user_id=user_id)
        progress.finish()
    except Exception as exc:
        logger.exception("Sync für Benutzer %s fehlgeschlagen", user_id)
        progress.finish(str(exc)[:500])
    finally:
        db.close()


@app.post("/sync-my")
def sync_my(current_user: User = Depends(require_user)):
    if not progress.try_start():
        raise HTTPException(status_code=409, detail="Ein Sync läuft bereits.")

    threading.Thread(target=_run_sync_user, args=(current_user.id,), daemon=True).start()
    return {"status": "started"}


def _run_resync_all():
    db = SessionLocal()
    try:
        resync_all(db, progress=progress)
        progress.finish()
    except Exception as exc:
        logger.exception("Vollständiger erneuter Sync fehlgeschlagen")
        progress.finish(str(exc)[:500])
    finally:
        db.close()


@app.post("/resync-all")
def resync_all_endpoint(current_user: User = Depends(require_admin)):
    if not progress.try_start():
        raise HTTPException(status_code=409, detail="Ein Sync läuft bereits.")

    threading.Thread(target=_run_resync_all, daemon=True).start()
    return {"status": "started"}


@app.get("/sync-status")
def sync_status(current_user: User = Depends(require_user)):
    return progress.get_state()
