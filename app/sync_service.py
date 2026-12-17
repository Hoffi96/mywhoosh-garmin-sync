import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.credentials import get_garmin_credentials, get_mywhoosh_credentials
from app.database import SessionLocal
from app.models import Activity, User, UserCredential
from app.mywhoosh import MyWhooshClient, MyWhooshError, parse_activity
from app.fit_tools import fix_fit, FitFixError
from app.garmin import GarminClient, GarminError

logger = logging.getLogger(__name__)


def upsert_activity(
    db: Session,
    parsed: dict,
    user_id: int | None = None,
) -> Activity:
    activity = (
        db.query(Activity)
        .filter(Activity.mywhoosh_id == parsed["mywhoosh_id"])
        .one_or_none()
    )

    if not activity:
        activity = Activity(mywhoosh_id=parsed["mywhoosh_id"])
        db.add(activity)

    if user_id is not None and activity.user_id is None:
        activity.user_id = user_id

    for key, value in parsed.items():
        if key != "mywhoosh_id":
            setattr(activity, key, value)

    activity.updated_at = datetime.utcnow()

    if activity.sync_status != "synced":
        activity.sync_status = "pending"

    db.commit()
    db.refresh(activity)
    return activity


def refresh_user_activities(
    db: Session,
    user: User,
    limit: int = 100,
) -> tuple[int, int]:
    email, password = get_mywhoosh_credentials(db, user)
    client = MyWhooshClient(email=email, password=password)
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

            upsert_activity(db, parsed, user_id=user.id)

            if existing:
                updated += 1
            else:
                created += 1

        except Exception as exc:
            logger.warning("Aktivität konnte nicht verarbeitet werden: %s", exc)

    return created, updated


def refresh_activities(db: Session, limit: int = 100) -> tuple[int, int]:
    users = (
        db.query(User)
        .join(UserCredential, UserCredential.user_id == User.id)
        .filter(User.is_active.is_(True))
        .filter(UserCredential.mywhoosh_email.isnot(None))
        .filter(UserCredential.mywhoosh_password.isnot(None))
        .all()
    )

    created = 0
    updated = 0

    for user in users:
        try:
            user_created, user_updated = refresh_user_activities(db, user, limit=limit)
            created += user_created
            updated += user_updated
        except Exception as exc:
            logger.warning(
                "MyWhoosh-Aktivitäten für Benutzer %s konnten nicht geladen werden: %s",
                user.email,
                exc,
            )

    return created, updated


def sync_activity(db: Session, activity_id: int) -> Activity:
    activity = db.get(Activity, activity_id)

    if not activity:
        raise ValueError("Aktivität nicht gefunden.")

    if activity.sync_status == "synced":
        return activity

    if not activity.user_id:
        activity.sync_status = "failed"
        activity.sync_error = "Kein Benutzer für diese Aktivität zugewiesen."
        db.commit()
        db.refresh(activity)
        return activity

    user = db.get(User, activity.user_id)

    if not user:
        activity.sync_status = "failed"
        activity.sync_error = "Benutzer für diese Aktivität wurde nicht gefunden."
        db.commit()
        db.refresh(activity)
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
        mywhoosh_email, mywhoosh_password = get_mywhoosh_credentials(db, user)
        garmin_email, garmin_password = get_garmin_credentials(db, user)

        client = MyWhooshClient(
            email=mywhoosh_email,
            password=mywhoosh_password,
        )
        fit_bytes = client.download_fit(activity.activity_file_id)

        try:
            fit_bytes = fix_fit(
                fit_bytes,
                activity_name=activity.name or "MyWhoosh Ride",
                training_stress_score=activity.training_stress_score,
            )
        except FitFixError as exc:
            logger.warning("FIT-Korrektur übersprungen: %s", exc)

        garmin = GarminClient(
            email=garmin_email,
            password=garmin_password,
            user_id=user.id,
        )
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


def sync_pending(
    db: Session,
    limit: int | None = None,
    progress=None,
    user_id: int | None = None,
) -> list[Activity]:
    query = (
        db.query(Activity)
        .filter(Activity.sync_status.in_(["pending", "failed"]))
        .order_by(Activity.start_time.desc().nullslast(), Activity.id.desc())
    )

    if user_id is not None:
        query = query.filter(Activity.user_id == user_id)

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


def resync_all(db: Session, progress=None) -> list[Activity]:
    activities = (
        db.query(Activity)
        .order_by(Activity.start_time.desc().nullslast(), Activity.id.desc())
        .all()
    )

    if progress:
        progress.set_total(len(activities))

    garmin_clients: dict[int, GarminClient] = {}

    for activity in activities:
        if progress:
            progress.item_start(activity.name)

        if not activity.garmin_activity_id:
            if progress:
                progress.item_done("skipped")
            continue

        if not activity.user_id:
            if progress:
                progress.item_done("failed")
            continue

        user = db.get(User, activity.user_id)

        if not user:
            if progress:
                progress.item_done("failed")
            continue

        try:
            if user.id not in garmin_clients:
                garmin_email, garmin_password = get_garmin_credentials(db, user)
                garmin_clients[user.id] = GarminClient(
                    email=garmin_email,
                    password=garmin_password,
                    user_id=user.id,
                )

            garmin_clients[user.id].delete_activity(activity.garmin_activity_id)
            activity.sync_status = "pending"
            activity.sync_error = None
            activity.garmin_activity_id = None
            activity.synced_at = None
            db.commit()
        except Exception as exc:
            activity.sync_status = "synced"
            activity.sync_error = f"Erneuter Sync übersprungen: {exc}"[:4000]
            db.commit()

            if progress:
                progress.item_done("failed")
            continue

        if progress:
            progress.item_done("pending")

    if progress:
        progress.reset_counts()

    return sync_pending(db, progress=progress)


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
