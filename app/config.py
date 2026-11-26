import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

MYWHOOSH_EMAIL = os.getenv("MYWHOOSH_EMAIL", "")
MYWHOOSH_PASSWORD = os.getenv("MYWHOOSH_PASSWORD", "")

GARMIN_EMAIL = os.getenv("GARMIN_EMAIL", "")
GARMIN_PASSWORD = os.getenv("GARMIN_PASSWORD", "")

INITIAL_ADMIN_EMAIL = os.getenv("INITIAL_ADMIN_EMAIL", "")
INITIAL_ADMIN_PASSWORD = os.getenv("INITIAL_ADMIN_PASSWORD", "")

SYNC_INTERVAL_MINUTES = int(os.getenv("SYNC_INTERVAL_MINUTES", "15"))
SYNC_HISTORY_ON_START = os.getenv("SYNC_HISTORY_ON_START", "false").lower() == "true"
FIT_FIX_ENABLED = os.getenv("FIT_FIX_ENABLED", "true").lower() == "true"

MYWHOOSH_API_BASE = os.getenv("MYWHOOSH_API_BASE", "https://services.mywhoosh.com")
MYWHOOSH_LOGIN_PATH = os.getenv("MYWHOOSH_LOGIN_PATH", "/http-service/api/login")
MYWHOOSH_ACTIVITIES_BASE = os.getenv(
    "MYWHOOSH_ACTIVITIES_BASE",
    "https://service14.mywhoosh.com/v2/",
).rstrip("/") + "/"
MYWHOOSH_ACTIVITIES_PATH = os.getenv(
    "MYWHOOSH_ACTIVITIES_PATH",
    "rider/profile/activities",
)
MYWHOOSH_ACTIVITY_DOWNLOAD_PATH = os.getenv(
    "MYWHOOSH_ACTIVITY_DOWNLOAD_PATH",
    "rider/profile/download-activity-file",
)

APP_TITLE = os.getenv("APP_TITLE", "MyWhoosh → Garmin Sync")
GARMIN_TOKEN_DIR = str(DATA_DIR / "garmin_tokens")
