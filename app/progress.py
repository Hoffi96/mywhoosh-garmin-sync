import threading
from datetime import datetime

_lock = threading.Lock()

_state = {
    "running": False,
    "phase": "idle",
    "total": 0,
    "processed": 0,
    "synced": 0,
    "failed": 0,
    "skipped": 0,
    "current": None,
    "error": None,
    "started_at": None,
    "finished_at": None,
}


def get_state() -> dict:
    with _lock:
        data = dict(_state)
    total = data["total"]
    data["percent"] = round(data["processed"] / total * 100) if total else 0
    return data


def try_start() -> bool:
    with _lock:
        if _state["running"]:
            return False
        _state.update(
            running=True,
            phase="Vorbereitung",
            total=0,
            processed=0,
            synced=0,
            failed=0,
            skipped=0,
            current=None,
            error=None,
            started_at=datetime.utcnow().isoformat(),
            finished_at=None,
        )
        return True


def set_total(total: int) -> None:
    with _lock:
        _state["total"] = total
        _state["phase"] = "Synchronisiere"


def reset_counts() -> None:
    with _lock:
        _state["processed"] = 0
        _state["synced"] = 0
        _state["failed"] = 0
        _state["skipped"] = 0


def item_start(name: str | None) -> None:
    with _lock:
        _state["current"] = name or "Aktivität"


def item_done(status: str) -> None:
    with _lock:
        _state["processed"] += 1
        if status == "synced":
            _state["synced"] += 1
        elif status == "skipped":
            _state["skipped"] += 1
        else:
            _state["failed"] += 1


def finish(error: str | None = None) -> None:
    with _lock:
        _state["running"] = False
        _state["phase"] = "Fehler" if error else "Fertig"
        _state["error"] = error
        _state["current"] = None
        _state["finished_at"] = datetime.utcnow().isoformat()
