import os
import json
import tempfile
import portalocker
from datetime import datetime

PROGRESS_FILE = os.path.join(os.path.dirname(__file__), "user_progress.json")
LOCK_FILE = PROGRESS_FILE + ".lock"
DEFAULT_VAULT_UNLOCK_AT = "2026-12-07T00:00"

def _load_data_unlocked():
    if not os.path.exists(PROGRESS_FILE):
        return {}

    try:
        with open(PROGRESS_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
    except OSError as exc:
        raise RuntimeError("Unable to read progress file.") from exc

    if not content:
        return {}

    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        corrupt_path = PROGRESS_FILE + ".corrupt"
        os.replace(PROGRESS_FILE, corrupt_path)
        raise RuntimeError(
            f"Progress JSON was malformed. It was preserved at {corrupt_path}"
        ) from exc


def load_data():
    with portalocker.Lock(
        LOCK_FILE,
        mode="a+",
        timeout=10,
        flags=portalocker.LOCK_SH
    ):
        return _load_data_unlocked()


def _save_data_unlocked(data):
    directory = os.path.dirname(PROGRESS_FILE)
    fd, temp_path = tempfile.mkstemp(dir=directory, prefix=".user_progress.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_path, PROGRESS_FILE)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def save_data(data):
    with portalocker.Lock(
        LOCK_FILE,
        mode="a+",
        timeout=10,
        flags=portalocker.LOCK_EX
    ):
        _save_data_unlocked(data)


def update_data(callback):
    """Runs a load-modify-save sequence under an exclusive file lock."""
    with portalocker.Lock(
        LOCK_FILE,
        mode="a+",
        timeout=10,
        flags=portalocker.LOCK_EX
    ):
        data = _load_data_unlocked()
        result = callback(data)
        if result is not None:
            data = result
        _save_data_unlocked(data)
        return data

def get_progress():
    return load_data()

def set_progress(key, value):
    def update(data):
        data[key] = {
            "value": value,
            "timestamp": datetime.now().isoformat()
        }
        return data
    update_data(update)

def reset_progress():
    with portalocker.Lock(
        LOCK_FILE,
        mode="a+",
        timeout=10,
        flags=portalocker.LOCK_EX
    ):
        if os.path.exists(PROGRESS_FILE):
            os.remove(PROGRESS_FILE)


def get_vault_unlock_settings():
    settings = load_data().get("vault_unlock_settings", {})
    if not isinstance(settings, dict):
        settings = {}

    return {
        "unlocked": settings.get("unlocked", False),
        "unlock_at": settings.get("unlock_at", DEFAULT_VAULT_UNLOCK_AT),
        "unlocked_at": settings.get("unlocked_at", DEFAULT_VAULT_UNLOCK_AT)
    }


def save_vault_unlock_settings(unlocked, unlock_at):
    settings = {}
    def update(data):
        nonlocal settings
        settings = {
            "unlocked": unlocked,
            "unlock_at": unlock_at,
            "unlocked_at": datetime.now().isoformat(timespec="minutes") if unlocked else unlock_at
        }
        data["vault_unlock_settings"] = settings
        return data
    update_data(update)
    return settings


# ---------------------------
# --- NEW VAULT FUNCTIONS ---
# ---------------------------

def init_vault():
    """Initializes the vault with a start date if it doesn't exist."""
    def update(data):
        if "vault" not in data:
            data["vault"] = {
                "start_date": datetime.now().strftime("%Y-%m-%d"),
                "opened_days": [],
                "released_days": [],
                "penalty_usage": {
                    "by_day": {},
                    "by_penalty": {}
                }
            }
        elif "penalty_usage" not in data["vault"]:
            data["vault"]["penalty_usage"] = {
                "by_day": {},
                "by_penalty": {}
            }
        if "released_days" not in data["vault"]:
            data["vault"]["released_days"] = []
        return data
    return update_data(update)["vault"]

def open_vault_day(day_number):
    """Marks a specific day as opened."""
    def update(data):
        vault = data.setdefault("vault", {
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "opened_days": [],
            "released_days": [],
            "penalty_usage": {"by_day": {}, "by_penalty": {}}
        })
        if day_number not in vault.setdefault("opened_days", []):
            vault["opened_days"].append(day_number)
        return data
    update_data(update)


def release_vault_day(day_number):
    """Allows access to a missed day without marking its note as viewed."""
    def update(data):
        vault = data.setdefault("vault", {
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "opened_days": [],
            "released_days": [],
            "penalty_usage": {"by_day": {}, "by_penalty": {}}
        })
        released_days = vault.setdefault("released_days", [])
        if day_number not in released_days:
            released_days.append(day_number)
        return data
    update_data(update)


def record_penalty_usage(day_number, penalty_text, penalty_type=None, legacy_type=None):
    """Assigns a penalty obligation and counts overall penalty usage."""
    added = False
    def update(data):
        nonlocal added
        vault = data.setdefault("vault", {
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "opened_days": [],
            "released_days": [],
            "penalty_usage": {"by_day": {}, "by_penalty": {}}
        })
        usage = vault.setdefault("penalty_usage", {"by_day": {}, "by_penalty": {}})
        by_day = usage.setdefault("by_day", {})
        by_penalty = usage.setdefault("by_penalty", {})
        day_key = str(day_number)

        if day_key in by_day:
            existing = by_day[day_key]
            if penalty_type is None:
                return data
            obligations = existing.get("penalties")
            if not isinstance(obligations, list):
                obligations = []
                legacy_penalty = existing.get("penalty")
                if legacy_penalty:
                    obligations.append({
                        "type": legacy_type or penalty_type,
                        "penalty": legacy_penalty,
                        "timestamp": existing.get("timestamp"),
                        "completed_at": existing.get("completed_at")
                    })
                existing.clear()
                existing["penalties"] = obligations
            for obligation in obligations:
                if obligation.get("type") == penalty_type:
                    return data
            obligations.append({
                "type": penalty_type,
                "penalty": penalty_text,
                "timestamp": datetime.now().isoformat()
            })
            added = True
        else:
            by_day[day_key] = {
                "penalties": [{
                    "type": penalty_type or "missed_day",
                    "penalty": penalty_text,
                    "timestamp": datetime.now().isoformat()
                }]
            }
            added = True
        if added:
            by_penalty[penalty_text] = by_penalty.get(penalty_text, 0) + 1
        return data
    update_data(update)
    return penalty_text


def mark_penalty_completed(day_number, penalty_type, penalty_text):
    """Records completion of one named penalty obligation."""
    completed = False
    def update(data):
        nonlocal completed
        day_usage = (
            data.get("vault", {})
            .get("penalty_usage", {})
            .get("by_day", {})
            .get(str(day_number))
        )
        if not day_usage:
            return data
        obligations = day_usage.get("penalties")
        if not isinstance(obligations, list):
            if day_usage.get("penalty") != penalty_text:
                return data
            timestamp = day_usage.get("timestamp")
            day_usage.clear()
            day_usage["penalties"] = [{
                "type": penalty_type,
                "penalty": penalty_text,
                "timestamp": timestamp,
                "completed_at": datetime.now().isoformat()
            }]
            completed = True
            return data
        for obligation in obligations:
            if (
                obligation.get("type") == penalty_type
                and obligation.get("penalty") == penalty_text
            ):
                obligation["completed_at"] = datetime.now().isoformat()
                completed = True
                return data
        return data
    update_data(update)
    return completed