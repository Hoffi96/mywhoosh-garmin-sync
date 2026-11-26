import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Activity
from app.mywhoosh import MyWhooshClient, MyWhooshError, parse_activity
from app.fit_tools import fix_fit, FitFixError
from app.garmin import GarminClient, GarminError

logger = logging.getLogger(__name__)


def upsert_activity(db: Session, parsed: dict) -> Activity:
    activity = (
        db.query(Activity)
        .filter(Activity.mywhoosh_id == parsed["mywhoosh_id"])
        .one_or_none()
    )

    if not activity:
        activity = Activity(mywhoosh_id=parsed["mywhoosh_id"])
        db.add(activity)

    for key, value in parsed.items():
        if key != "mywhoosh_id":
            setattr(activity, key, value)

    activity.updated_at = datetime.utcnow()

    if activity.sync_status != "synced":
        activity.sync_status = "pending"

    db.commit()
    db.refresh(activity)
    return activity


def refresh_activities(db: Session, limit: int = 100) -> tuple[int, int]:
    client = MyWhooshClient()
    raw_activities = client.get_activities(limit=limit)

    created = 0
    updated = 0

    for raw in raw_activities:
        try:
            parsed = parse_activity(raw)
            existing = (
                db.query(Activity)
                .filter(Activity.mywhoosh_id == parsed["mywhoosh_id"])
                .one_or_none()
            )

            upsert_activity(db, parsed)

            if existing:
                updated += 1
            else:
                created += 1

        except Exception as exc:
            logger.warning("Aktivität konnte nicht verarbeitet werden: %s", exc)

    return created, updated


def sync_activity(db: Session, activity_id: int) -> Activity:
    activity = db.get(Activity, activity_id)

    if not activity:
        raise ValueError("Aktivität nicht gefunden.")

    if activity.sync_status == "synced":
        return activity

    if not activity.activity_file_id:
        activity.sync_status = "failed"
        activity.sync_error = "Keine MyWhoosh activityFileId vorhanden. Führe zuerst /refresh aus."
        db.commit()
        db.refresh(activity)
        return activity

    activity.sync_status = "syncing"
    activity.sync_error = None
    db.commit()

    try:
        client = MyWhooshClient()
        fit_bytes = client.download_fit(activity.activity_file_id)

        try:
            fit_bytes = fix_fit(fit_bytes, activity_name=activity.name)
        except FitFixError as exc:
            logger.warning("FIT-Korrektur übersprungen: %s", exc)

        garmin = GarminClient()
        filename = f"mywhoosh_{activity.mywhoosh_id}.fit"
        garmin_activity_id = garmin.upload_fit(fit_bytes, filename)

        activity.sync_status = "synced"
        activity.garmin_activity_id = garmin_activity_id
        activity.synced_at = datetime.utcnow()
        db.commit()

        logger.info(
            "Aktivität %s erfolgreich zu Garmin synchronisiert.",
            activity.mywhoosh_id,
        )

    except Exception as exc:
        activity.sync_status = "failed"
        activity.sync_error = str(exc)[:4000]
        db.commit()
        logger.exception("Sync fehlgeschlagen für Aktivität %s", activity.mywhoosh_id)

    db.refresh(activity)
    return activity


def sync_pending(db: Session, limit: int | None = None, progress=None) -> list[Activity]:
    query = (
        db.query(Activity)
        .filter(Activity.sync_status.in_(["pending", "failed"]))
        .order_by(Activity.start_time.desc().nullslast(), Activity.id.desc())
    )

    if limit:
        query = query.limit(limit)

    activities = query.all()
    results = []

    if progress:
        progress.set_total(len(activities))

    for activity in activities:
        if progress:
            progress.item_start(activity.name)

        db.expire(activity)
        result = sync_activity(db, activity.id)
        results.append(result)

        if progress:
            progress.item_done(result.sync_status)

    return results


def run_automatic_sync():
    db = SessionLocal()
    try:
        created, updated = refresh_activities(db)
        logger.info(
            "Automatischer MyWhoosh-Scan: %s neu, %s aktualisiert.",
            created,
            updated,
        )
        sync_pending(db)
    finally:
        db.close()
