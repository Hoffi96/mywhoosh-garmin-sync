import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import SYNC_INTERVAL_MINUTES, SYNC_HISTORY_ON_START
from app.sync_service import run_automatic_sync, sync_pending
from app.database import SessionLocal

logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler(timezone="UTC")


def start_scheduler():
    if scheduler.get_jobs():
        return

    scheduler.add_job(
        run_automatic_sync,
        "interval",
        minutes=SYNC_INTERVAL_MINUTES,
        id="mywhoosh_autosync",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )

    scheduler.start()
    logger.info("Automatischer Sync aktiv: alle %s Minuten.", SYNC_INTERVAL_MINUTES)

    if SYNC_HISTORY_ON_START:
        db = SessionLocal()
        try:
            sync_pending(db)
        finally:
            db.close()
