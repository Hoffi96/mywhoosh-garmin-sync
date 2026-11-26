import logging
import os
from pathlib import Path

from garminconnect import Garmin

from app.config import GARMIN_EMAIL, GARMIN_PASSWORD, GARMIN_TOKEN_DIR

logger = logging.getLogger(__name__)


class GarminError(Exception):
    pass


class GarminClient:
    def __init__(self):
        if not GARMIN_EMAIL or not GARMIN_PASSWORD:
            raise GarminError("GARMIN_EMAIL oder GARMIN_PASSWORD fehlt.")

        os.makedirs(GARMIN_TOKEN_DIR, exist_ok=True)
        self.client = Garmin(GARMIN_EMAIL, GARMIN_PASSWORD)

    def _login(self):
        try:
            self.client.login(GARMIN_TOKEN_DIR)
        except Exception as exc:
            raise GarminError(f"Garmin-Login fehlgeschlagen: {exc}") from exc

    def upload_fit(self, fit_bytes: bytes, filename: str) -> str | None:
        self._login()

        temp_path = Path("/tmp") / filename
        temp_path.write_bytes(fit_bytes)

        try:
            result = self.client.upload_activity(str(temp_path))
            logger.info("Garmin-Upload-Ergebnis: %s", result)

            activity_id = None
            if isinstance(result, dict):
                activity_id = (
                    result.get("activityId")
                    or result.get("activity_id")
                    or result.get("detailedImportResult", {}).get("activityId")
                )

            return str(activity_id) if activity_id else None
        except Exception as exc:
            message = str(exc)

            # Garmin meldet eine bereits importierte FIT-Datei mit HTTP 409
            # und dem internen Code 202 zurueck. Das ist kein Sync-Fehler.
            if "409" in message and "Duplicate Activity" in message:
                logger.info(
                    "Garmin hat die Aktivitaet bereits importiert: %s",
                    filename,
                )
                return None

            raise GarminError(f"Garmin-Upload fehlgeschlagen: {exc}") from exc
        finally:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def delete_activity(self, activity_id: str) -> bool:
        self._login()

        method = getattr(self.client, "delete_activity", None)
        if not callable(method):
            method = getattr(self.client, "delete_activity_by_id", None)

        if not callable(method):
            raise GarminError(
                "Die installierte garminconnect-Version unterstützt kein Löschen von Aktivitäten."
            )

        try:
            method(str(activity_id))
            logger.info("Garmin-Aktivität %s gelöscht.", activity_id)
            return True
        except Exception as exc:
            message = str(exc)

            # Eine bereits gelöschte Aktivität gilt als erfolgreich entfernt.
            if "404" in message:
                logger.info("Garmin-Aktivität %s ist nicht mehr vorhanden.", activity_id)
                return True

            raise GarminError(
                f"Garmin-Aktivität {activity_id} konnte nicht gelöscht werden: {exc}"
            ) from exc
