import logging
from pathlib import Path

from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import APP_TITLE
from app.database import get_db, init_db
from app.models import Activity
from app.sync_service import refresh_activities, sync_activity, sync_pending
from app.scheduler import start_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger(__name__)

app = FastAPI(title=APP_TITLE)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


@app.on_event("startup")
def startup():
    init_db()
    start_scheduler()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index(request: Request, db: Session = Depends(get_db)):
    activities = (
        db.query(Activity)
        .order_by(Activity.start_time.desc().nullslast(), Activity.id.desc())
        .all()
    )

    return templates.TemplateResponse(
        "index.html",
        {"request": request, "activities": activities, "title": APP_TITLE},
    )


@app.post("/refresh")
def refresh(db: Session = Depends(get_db)):
    try:
        created, updated = refresh_activities(db)
        return {"status": "ok", "created": created, "updated": updated}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/sync/{activity_id}")
def sync_single(activity_id: int, db: Session = Depends(get_db)):
    try:
        activity = sync_activity(db, activity_id)
        return {
            "status": "ok",
            "activity_id": activity.id,
            "sync_status": activity.sync_status,
            "error": activity.sync_error,
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/sync-all")
def sync_all(db: Session = Depends(get_db)):
    try:
        results = sync_pending(db)
        return {
            "status": "ok",
            "processed": len(results),
            "synced": sum(1 for a in results if a.sync_status == "synced"),
            "failed": sum(1 for a in results if a.sync_status == "failed"),
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))
