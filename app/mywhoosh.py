import json
import logging
import uuid
from datetime import datetime
from typing import Any

import requests

from app.config import (
    MYWHOOSH_API_BASE,
    MYWHOOSH_EMAIL,
    MYWHOOSH_PASSWORD,
    MYWHOOSH_LOGIN_PATH,
    MYWHOOSH_ACTIVITIES_PATH,
    MYWHOOSH_ACTIVITY_DOWNLOAD_PATH,
)

logger = logging.getLogger(__name__)

TOKEN_KEYS = {
    "token",
    "accesstoken",
    "access_token",
    "jwt",
    "jwttoken",
    "authtoken",
    "auth_token",
    "sessionid",
    "session_id",
}


class MyWhooshError(Exception):
    pass


class MyWhooshClient:
    def __init__(self):
        self.base_url = MYWHOOSH_API_BASE.rstrip("/")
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
        if not MYWHOOSH_EMAIL or not MYWHOOSH_PASSWORD:
            raise MyWhooshError("MYWHOOSH_EMAIL oder MYWHOOSH_PASSWORD fehlt.")

        url = f"{self.base_url}{MYWHOOSH_LOGIN_PATH}"
        response = self.session.post(
            url,
            json={
                "Username": MYWHOOSH_EMAIL,
                "Password": MYWHOOSH_PASSWORD,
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
        logger.info("MyWhoosh-Login-Antwort-Schlüssel: %s", list(data.keys()))

        token = self._find_token(data)

        if not token:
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

                if normalized_key in TOKEN_KEYS and isinstance(item, str) and item:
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

        url = f"{self.base_url}{MYWHOOSH_ACTIVITIES_PATH}"
        params = {"pageSize": limit, "page": 1}
        response = self.session.get(url, params=params, timeout=30)

        if response.status_code == 401:
            self.login()
            response = self.session.get(url, params=params, timeout=30)

        if response.status_code >= 400:
            raise MyWhooshError(
                f"MyWhoosh-Aktivitäten konnten nicht geladen werden: "
                f"HTTP {response.status_code}: {response.text[:500]}"
            )

        data = self._json(response)
        activities = (
            data.get("data", {}).get("list")
            or data.get("data", {}).get("records")
            or data.get("list")
            or data.get("records")
            or data.get("data")
        )

        if not isinstance(activities, list):
            raise MyWhooshError(
                "MyWhoosh-Aktivitätsliste konnte nicht interpretiert werden. "
                f"Antwort: {json.dumps(data)[:1000]}"
            )

        return activities

    def download_fit(self, activity_id: str) -> bytes:
        if not self.token:
            self.login()

        path = MYWHOOSH_ACTIVITY_DOWNLOAD_PATH.format(activity_id=activity_id)
        response = self.session.get(f"{self.base_url}{path}", timeout=120)

        if response.status_code >= 400:
            raise MyWhooshError(
                f"FIT-Download fehlgeschlagen für {activity_id}: "
                f"HTTP {response.status_code}: {response.text[:500]}"
            )

        return response.content


def parse_activity(raw: dict[str, Any]) -> dict[str, Any]:
    def first(*keys, default=None):
        for key in keys:
            if key in raw and raw[key] is not None:
                return raw[key]
        return default

    activity_id = str(first("id", "activityId", "activity_id", "rideId", default=""))
    if not activity_id:
        raise ValueError("MyWhoosh-Aktivität ohne ID.")

    start_raw = first(
        "startTime", "start_time", "startTimeMillis", "createdTime", "createdAt"
    )
    start_time = None
    if start_raw:
        if isinstance(start_raw, (int, float)):
            start_time = datetime.utcfromtimestamp(
                start_raw / 1000 if start_raw > 1e11 else start_raw
            )
        else:
            try:
                start_time = datetime.fromisoformat(str(start_raw).replace("Z", "+00:00"))
            except ValueError:
                start_time = None

    return {
        "mywhoosh_id": activity_id,
        "name": str(first("name", "title", "activityName", default="MyWhoosh Activity")),
        "start_time": start_time,
        "duration_seconds": int(first("duration", "durationSeconds", "ridingTime", default=0) or 0),
        "distance_meters": float(first("distance", "distanceMeters", default=0) or 0),
        "average_power_watts": float(first("avgPower", "averagePower", "avgWatts", default=0) or 0),
        "max_power_watts": float(first("maxPower", "maxWatts", default=0) or 0),
        "average_heart_rate": float(first("avgHr", "averageHeartRate", "avgHeartRate", default=0) or 0),
        "max_heart_rate": float(first("maxHr", "maxHeartRate", default=0) or 0),
        "average_cadence": float(first("avgCadence", "averageCadence", default=0) or 0),
        "total_work_kj": float(first("work", "totalWork", "kj", default=0) or 0),
        "training_stress_score": float(first("tss", "trainingStressScore", default=0) or 0),
        "intensity_factor": float(first("if", "intensityFactor", default=0) or 0),
        "raw_payload": json.dumps(raw, ensure_ascii=False),
    }
