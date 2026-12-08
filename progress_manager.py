import os
import json
from datetime import datetime

PROGRESS_FILE = os.path.join(os.path.dirname(__file__), "user_progress.json")
DEFAULT_VAULT_UNLOCK_AT = "2026-12-07T00:00"

def load_data():
    if not os.path.exists(PROGRESS_FILE):
        return {}

    try:
        with open(PROGRESS_FILE, "r") as f:
            content = f.read().strip()
            if not content:
                os.remove(PROGRESS_FILE)
                return {}
            return json.loads(content)
    except Exception:
        os.remove(PROGRESS_FILE)
        return {}


def save_data(data):
    with open(PROGRESS_FILE, "w") as f:
        json.dump(data, f, indent=2)

def get_progress():
    return load_data()

def set_progress(key, value):
    data = load_data()
    data[key] = {
        "value": value,
        "timestamp": datetime.now().isoformat()
    }
    save_data(data)

def reset_progress():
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
    data = load_data()
    settings = {
        "unlocked": unlocked,
        "unlock_at": unlock_at,
        "unlocked_at": datetime.now().isoformat(timespec="minutes") if unlocked else unlock_at
    }
    data["vault_unlock_settings"] = settings
    save_data(data)
    return settings


# ---------------------------
# --- NEW VAULT FUNCTIONS ---
# ---------------------------

def init_vault():
    """Initializes the vault with a start date if it doesn't exist."""
    data = load_data()
    if "vault" not in data:
        data["vault"] = {
            "start_date": datetime.now().strftime("%Y-%m-%d"),
            "opened_days": [], # List of integers representing days she successfully opened
            "released_days": [],
            "penalty_usage": {
                "by_day": {},
                "by_penalty": {}
            }
        }
        save_data(data)
    elif "penalty_usage" not in data["vault"]:
        data["vault"]["penalty_usage"] = {
            "by_day": {},
            "by_penalty": {}
        }
        save_data(data)
    if "released_days" not in data["vault"]:
        data["vault"]["released_days"] = []
        save_data(data)
    return data["vault"]

def open_vault_day(day_number):
    """Marks a specific day as opened."""
    data = load_data()
    if "vault" not in data:
        init_vault()
        data = load_data()
    if "vault" in data and day_number not in data["vault"]["opened_days"]:
        data["vault"]["opened_days"].append(day_number)
        save_data(data)


def release_vault_day(day_number):
    """Allows access to a missed day without marking its note as viewed."""
    data = load_data()
    if "vault" not in data:
        init_vault()
        data = load_data()

    released_days = data["vault"].setdefault("released_days", [])
    if day_number not in released_days:
        released_days.append(day_number)
        save_data(data)


def record_penalty_usage(day_number, penalty_text):
    """Assigns a penalty once per vault day and counts overall penalty usage."""
    data = load_data()
    if "vault" not in data:
        data["vault"] = init_vault()
    vault = data["vault"]
    usage = vault.setdefault("penalty_usage", {"by_day": {}, "by_penalty": {}})
    by_day = usage.setdefault("by_day", {})
    by_penalty = usage.setdefault("by_penalty", {})
    day_key = str(day_number)

    if day_key in by_day:
        return by_day[day_key]["penalty"]

    by_day[day_key] = {
        "penalty": penalty_text,
        "timestamp": datetime.now().isoformat()
    }
    by_penalty[penalty_text] = by_penalty.get(penalty_text, 0) + 1
    save_data(data)
    return penalty_text


def mark_penalty_completed(day_number):
    """Records that the user reports completing a day's assigned penalty."""
    data = load_data()
    vault = data.get("vault", {})
    usage = vault.get("penalty_usage", {})
    day_usage = usage.get("by_day", {}).get(str(day_number))
    if not day_usage:
        return False

    day_usage["completed_at"] = datetime.now().isoformat()
    save_data(data)
    return True