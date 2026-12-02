import json
import logging
import os
import uuid
from datetime import datetime
from typing import Any

import requests

from app.config import (
    MYWHOOSH_API_BASE,
    MYWHOOSH_EMAIL,
    MYWHOOSH_PASSWORD,
    MYWHOOSH_LOGIN_PATH,
    MYWHOOSH_ACTIVITIES_BASE,
    MYWHOOSH_ACTIVITIES_PATH,
    MYWHOOSH_ACTIVITY_DOWNLOAD_PATH,
)

logger = logging.getLogger(__name__)

FTP_WATTS = float(os.getenv("FTP_WATTS", "0") or 0)


class MyWhooshError(Exception):
    pass


class MyWhooshSessionConflictError(MyWhooshError):
    pass


class MyWhooshClient:
    def __init__(
        self,
        email: str | None = None,
        password: str | None = None,
    ):
        self.email = email or MYWHOOSH_EMAIL
        self.password = password or MYWHOOSH_PASSWORD
        self.base_url = MYWHOOSH_API_BASE.rstrip("/")
        self.activities_base = MYWHOOSH_ACTIVITIES_BASE.rstrip("/") + "/"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "MyWhooshGarminSync/1.0",
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        )
        self.token: str | None = None

    def login(self):
        if not self.email or not self.password:
            raise MyWhooshError(
                "Keine MyWhoosh-Zugangsdaten hinterlegt. "
                "Bitte unter Zugangsdaten eintragen."
            )

        url = f"{self.base_url}{MYWHOOSH_LOGIN_PATH}"
        response = self.session.post(
            url,
            json={
                "Username": self.email,
                "Password": self.password,
                "Platform": "Android",
                "Action": 1001,
                "CorrelationId": str(uuid.uuid4()),
                "DeviceId": str(uuid.uuid4()),
                "Authorization": "",
            },
            timeout=30,
        )

        if response.status_code >= 400:
            raise MyWhooshError(
                f"MyWhoosh-Login fehlgeschlagen: HTTP {response.status_code}: {response.text[:500]}"
            )

        data = self._json(response)

        if data.get("Success") is False:
            message = data.get("Message") or "MyWhoosh-Login fehlgeschlagen."

            if "already logged in from another device" in message.lower():
                raise MyWhooshSessionConflictError(
                    "MyWhoosh ist bereits auf einem anderen Gerät angemeldet. "
                    "Bitte die andere MyWhoosh-Sitzung beenden und es erneut versuchen. "
                    f"MyWhoosh-Meldung: {message}"
                )

            raise MyWhooshError(f"MyWhoosh-Login fehlgeschlagen: {message}")

        token = self._find_token(data)

        if not token:
            logger.error(
                "MyWhoosh-Login ohne Token: HTTP %s | URL %s | Content-Type: %s | Body: %s",
                response.status_code,
                response.url,
                response.headers.get("Content-Type", ""),
                response.text[:5000],
            )
            raise MyWhooshError(
                "Kein MyWhoosh-Token gefunden. Bitte MYWHOOSH_LOGIN_PATH bzw. API-Antwort prüfen."
            )

        self.token = token
        self.session.headers["Authorization"] = f"Bearer {token}"
        logger.info("MyWhoosh-Login erfolgreich.")

    @staticmethod
    def _find_token(value: Any) -> str | None:
        if isinstance(value, dict):
            for key, item in value.items():
                normalized_key = str(key).lower().replace("-", "_")

                if normalized_key in {
                    "token",
                    "accesstoken",
                    "access_token",
                    "jwt",
                    "jwttoken",
                    "authtoken",
                    "auth_token",
                } and isinstance(item, str) and item:
                    return item

                found = MyWhooshClient._find_token(item)
                if found:
                    return found

        elif isinstance(value, list):
            for item in value:
                found = MyWhooshClient._find_token(item)
                if found:
                    return found

        return None

    def _json(self, response: requests.Response) -> dict[str, Any]:
        try:
            return response.json()
        except ValueError as exc:
            raise MyWhooshError(f"Ungültige JSON-Antwort: {response.text[:500]}") from exc

    def get_activities(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self.token:
            self.login()

        url = f"{self.activities_base}{MYWHOOSH_ACTIVITIES_PATH}"
        activities: list[dict[str, Any]] = []
        page = 1

        while True:
            response = self.session.post(
                url,
                json={"sortDate": "DESC", "page": page},
                timeout=30,
            )

            if response.status_code >= 400:
                raise MyWhooshError(
                    f"MyWhoosh-Aktivitäten konnten nicht geladen werden: "
                    f"HTTP {response.status_code}: {response.text[:500]}"
                )

            data = self._json(response).get("data", {})
            results = data.get("results", [])
            total_pages = int(data.get("totalPages", 1) or 1)

            if not isinstance(results, list):
                raise MyWhooshError(
                    "MyWhoosh-Aktivitätsliste konnte nicht interpretiert werden."
                )

            activities.extend(results)

            if page >= total_pages or len(activities) >= limit:
                break

            page += 1

        return activities[:limit]

    def download_fit(self, activity_file_id: str) -> bytes:
        if not self.token:
            self.login()

        url = f"{self.activities_base}{MYWHOOSH_ACTIVITY_DOWNLOAD_PATH}"
        response = self.session.post(
            url,
            json={"fileId": activity_file_id},
            timeout=30,
        )

        if response.status_code >= 400:
            raise MyWhooshError(
                f"FIT-Download fehlgeschlagen für {activity_file_id}: "
                f"HTTP {response.status_code}: {response.text[:500]}"
            )

        download_url = self._json(response).get("data")

        if not download_url or not isinstance(download_url, str):
            raise MyWhooshError(
                f"Keine signierte FIT-Download-URL für Aktivität {activity_file_id} erhalten."
            )

        fit_response = requests.get(download_url, timeout=120)

        if fit_response.status_code >= 400:
            raise MyWhooshError(
                f"FIT-Datei konnte nicht geladen werden für {activity_file_id}: "
                f"HTTP {fit_response.status_code}: {response.text[:500]}"
            )

        return fit_response.content


def estimate_tss(avg_power: float, duration_seconds: int) -> float:
    """Schätzt den TSS aus Durchschnittsleistung (statt NP) und FTP_WATTS."""
    if FTP_WATTS <= 0 or avg_power <= 0 or duration_seconds <= 0:
        return 0.0

    intensity = avg_power / FTP_WATTS
    return duration_seconds / 3600 * intensity * intensity * 100


def parse_activity(raw: dict[str, Any]) -> dict[str, Any]:
    def first(*keys, default=None):
        for key in keys:
            if key in raw and raw[key] is not None:
                return raw[key]
        return default

    activity_id = str(first("id", "activityId", "activity_id", default=""))
    if not activity_id:
        raise ValueError("MyWhoosh-Aktivität ohne ID.")

    file_id = str(first("activityFileId", "fileId", default=""))
    if not file_id:
        raise ValueError("MyWhoosh-Aktivität ohne activityFileId.")

    start_raw = first("startDatetime", "date", "startTime", "start_time")
    start_time = None

    if isinstance(start_raw, (int, float)):
        start_time = datetime.utcfromtimestamp(start_raw)
    elif isinstance(start_raw, str):
        try:
            start_time = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
        except ValueError:
            start_time = None

    duration_raw = first("rideDuration", "duration", "durationSeconds", "ridingTime", default="")
    duration_seconds = 0

    if isinstance(duration_raw, (int, float)):
        duration_seconds = int(duration_raw)
    elif isinstance(duration_raw, str) and ":" in duration_raw:
        parts = duration_raw.split(".")[0].split(":")
        if len(parts) == 3:
            duration_seconds = int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])

    distance = first("distance", "distanceMeters", default=0) or 0

    average_power = float(first("watt", "avgPower", "averagePower", "avgWatts", default=0) or 0)

    tss = float(first("tss", "trainingStressScore", default=0) or 0)
    if tss <= 0:
        tss = estimate_tss(average_power, duration_seconds)

    return {
        "mywhoosh_id": activity_id,
        "name": str(first("title", "name", "activityName", default="MyWhoosh Activity")),
        "start_time": start_time,
        "duration_seconds": duration_seconds,
        "distance_meters": float(distance) * 1000 if distance and distance < 10000 else float(distance),
        "average_power_watts": average_power,
        "max_power_watts": float(first("maxPower", "maxWatts", default=0) or 0),
        "average_heart_rate": float(first("heartrate", "avgHr", "averageHeartRate", "avgHeartRate", default=0) or 0),
        "max_heart_rate": float(first("maxHr", "maxHeartRate", default=0) or 0),
        "average_cadence": float(first("avgCadence", "averageCadence", default=0) or 0),
        "total_work_kj": float(first("work", "totalWork", "totalWorkout", "kj", default=0) or 0),
        "training_stress_score": tss,
        "intensity_factor": float(first("if", "intensityFactor", default=0) or 0),
        "raw_payload": json.dumps(raw, ensure_ascii=False),
        "activity_file_id": file_id,
    }
