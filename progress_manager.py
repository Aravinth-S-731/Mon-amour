import os
import json
from datetime import datetime

PROGRESS_FILE = os.path.join(os.path.dirname(__file__), "user_progress.json")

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