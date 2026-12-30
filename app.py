from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_wtf.csrf import CSRFProtect
from datetime import datetime, timedelta
from contextlib import closing
from utils import send_notification_email
from progress_manager import get_progress, set_progress, reset_progress, init_vault, open_vault_day, release_vault_day, record_penalty_usage, mark_penalty_completed, load_data, save_data, update_data
from werkzeug.utils import secure_filename
import hmac, re, os, json, sqlite3, time, hashlib, secrets

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-please-change")
csrf = CSRFProtect(app)
LOGIN_PIN = os.getenv("LOGIN_PIN", "").strip()
if LOGIN_PIN and not re.fullmatch(r"[0-9]{6}", LOGIN_PIN):
    raise RuntimeError("LOGIN_PIN must contain exactly 6 digits.")

AUTH_ATTEMPTS_DB = os.path.join(app.instance_path, "login_attempts.sqlite3")
ADMIN_PIN_FILE = os.path.join(app.instance_path, "admin_pin.json")
MAX_LOGIN_ATTEMPTS = 5
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60
os.makedirs(app.instance_path, exist_ok=True)


def init_login_attempt_store():
    with closing(sqlite3.connect(AUTH_ATTEMPTS_DB, timeout=5)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS login_attempts (
                    client_id TEXT PRIMARY KEY,
                    failed_attempts INTEGER NOT NULL,
                    window_started REAL NOT NULL,
                    locked_until REAL
                )
                """
            )


def get_login_lockout_seconds(client_id):
    now = time.time()
    with closing(sqlite3.connect(AUTH_ATTEMPTS_DB, timeout=5)) as connection:
        row = connection.execute(
            "SELECT locked_until FROM login_attempts WHERE client_id = ?",
            (client_id,)
        ).fetchone()
    if row and row[0] and row[0] > now:
        return int(row[0] - now + 0.999)
    return 0


def record_failed_login(client_id):
    now = time.time()
    with closing(sqlite3.connect(AUTH_ATTEMPTS_DB, timeout=5)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                DELETE FROM login_attempts
                WHERE window_started < ?
                  AND (locked_until IS NULL OR locked_until <= ?)
                """,
                (now - LOGIN_ATTEMPT_WINDOW_SECONDS, now)
            )
            row = connection.execute(
                "SELECT failed_attempts, window_started FROM login_attempts WHERE client_id = ?",
                (client_id,)
            ).fetchone()

            if not row or now - row[1] >= LOGIN_ATTEMPT_WINDOW_SECONDS:
                failed_attempts = 1
                window_started = now
            else:
                failed_attempts = row[0] + 1
                window_started = row[1]

            locked_until = (
                now + LOGIN_ATTEMPT_WINDOW_SECONDS
                if failed_attempts >= MAX_LOGIN_ATTEMPTS
                else None
            )
            connection.execute(
                """
                INSERT INTO login_attempts (client_id, failed_attempts, window_started, locked_until)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(client_id) DO UPDATE SET
                    failed_attempts = excluded.failed_attempts,
                    window_started = excluded.window_started,
                    locked_until = excluded.locked_until
                """,
                (client_id, failed_attempts, window_started, locked_until)
            )
    return LOGIN_ATTEMPT_WINDOW_SECONDS if locked_until else 0


def clear_login_attempts(client_id):
    with closing(sqlite3.connect(AUTH_ATTEMPTS_DB, timeout=5)) as connection:
        with connection:
            connection.execute("DELETE FROM login_attempts WHERE client_id = ?", (client_id,))


init_login_attempt_store()


def get_admin_pin_hash():
    if os.path.exists(ADMIN_PIN_FILE):
        try:
            with open(ADMIN_PIN_FILE, "r", encoding="utf-8") as f:
                stored = json.load(f)
            if isinstance(stored, dict) and stored.get("pin_hash"):
                return stored["pin_hash"]
        except (OSError, json.JSONDecodeError):
            pass
    configured_pin = os.getenv("ADMIN_PIN", "").strip()
    if configured_pin and re.fullmatch(r"[0-9]{6}", configured_pin):
        return hashlib.sha256(configured_pin.encode()).hexdigest()
    return hashlib.sha256(b"262921").hexdigest()


def save_admin_pin(pin):
    os.makedirs(app.instance_path, exist_ok=True)
    pin_hash = hashlib.sha256(pin.encode()).hexdigest()
    with open(ADMIN_PIN_FILE, "w", encoding="utf-8") as f:
        json.dump({"pin_hash": pin_hash}, f)
    return pin_hash


def create_admin_reset_code():
    code = f"{secrets.randbelow(1000000):06d}"
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    expires_at = time.time() + 10 * 60
    with closing(sqlite3.connect(AUTH_ATTEMPTS_DB, timeout=5)) as connection:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_reset_codes (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    code_hash TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            connection.execute(
                """
                INSERT INTO admin_reset_codes (id, code_hash, expires_at, used)
                VALUES (1, ?, ?, 0)
                ON CONFLICT(id) DO UPDATE SET
                    code_hash = excluded.code_hash,
                    expires_at = excluded.expires_at,
                    used = 0
                """,
                (code_hash, expires_at)
            )
    return code


def consume_admin_reset_code(code):
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    now = time.time()
    with closing(sqlite3.connect(AUTH_ATTEMPTS_DB, timeout=5)) as connection:
        with connection:
            row = connection.execute(
                "SELECT code_hash, expires_at, used FROM admin_reset_codes WHERE id = 1"
            ).fetchone()
            if not row or row[2] or row[1] <= now:
                return False
            if not hmac.compare_digest(row[0], code_hash):
                return False
            connection.execute(
                "UPDATE admin_reset_codes SET used = 1 WHERE id = 1"
            )
            return True

JOURNEY_ORDER = ["puzzle", "gallery", "name_guess", "poem", "timeline", "video"]
VAULT_UNLOCK_AT = datetime(2026, 12, 7, 0, 0)

# ⏳ Set session timeout to 60 minutes
app.permanent_session_lifetime = timedelta(minutes=60)

UPLOAD_FOLDER = "uploads/selfies"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# --- FILE PATHS & HELPER FUNCTIONS ---
NOTES_FILE = os.path.join(os.path.dirname(__file__), "vault_notes.json")
PENALTIES_FILE = os.path.join(os.path.dirname(__file__), "penalties.json")

def load_json(filepath, default_val):
    try:
        # Added encoding='utf-8' here
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default_val

def save_json(filepath, data):
    # Added encoding='utf-8' and ensure_ascii=False here
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

# Load the real notes once when the server starts
VAULT_NOTES = load_json(NOTES_FILE, {})


def get_vault_note(day_number):
    notes = load_json(NOTES_FILE, {})
    return notes.get(str(day_number), "I love you. 💜")


def ensure_weekly_penalty_schedule(target_datetime, now):
    """Creates and persists 2-3 random vault days for the current ISO week."""
    paused = False
    def update(data):
        nonlocal paused
        vault = data.setdefault("vault", {})
        schedules = vault.setdefault("weekly_penalty_schedules", {})
        penalty_usage = vault.setdefault("penalty_usage", {"by_day": {}, "by_penalty": {}})
        week_start = (now - timedelta(days=now.weekday())).replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0
        )
        week_key = week_start.strftime("%Y-%m-%d")
        paused = vault.get("weekly_schedule_paused", False)
        if paused:
            return data

        current_day = (now - target_datetime).days + 1
        carried_penalties = vault.setdefault("carried_weekly_penalties", [])
        recycled_days = set(vault.setdefault("recycled_scheduled_penalty_days", []))
        for scheduled_days in schedules.values():
            for day_number in scheduled_days:
                day_key = str(day_number)
                if day_number >= current_day or day_number in recycled_days:
                    continue
                usage = penalty_usage.get("by_day", {}).get(day_key, {})
                obligations = normalize_penalty_obligations(
                    usage,
                    day_number,
                    get_all_scheduled_days(data)
                )
                scheduled_obligation = next(
                    (item for item in obligations if item.get("type") == "scheduled"),
                    None
                )
                penalty_text = (
                    scheduled_obligation.get("penalty")
                    if scheduled_obligation
                    else None
                )
                if penalty_text and not scheduled_obligation.get("completed_at"):
                    usage_counts = penalty_usage.setdefault("by_penalty", {})
                    usage_counts[penalty_text] = max(0, usage_counts.get(penalty_text, 0) - 1)
                    if penalty_text not in carried_penalties:
                        carried_penalties.append(penalty_text)
                    recycled_days.add(day_number)
        vault["carried_weekly_penalties"] = carried_penalties
        vault["recycled_scheduled_penalty_days"] = sorted(recycled_days)

        if week_key not in schedules:
            week_end = week_start + timedelta(days=6)
            available_days = [
                day_number
                for day_number in range(1, 366)
                if week_start.date() <= (
                    target_datetime + timedelta(days=day_number - 1)
                ).date() <= week_end.date()
            ]
            if available_days:
                import random
                desired_count = min(len(available_days), random.randint(3, 4))
                schedules[week_key] = sorted(random.sample(available_days, desired_count))
        return data

    data = update_data(update)
    if paused:
        return []
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0
    )
    week_key = week_start.strftime("%Y-%m-%d")
    return data.get("vault", {}).get("weekly_penalty_schedules", {}).get(week_key, [])


def choose_penalty(penalties, penalty_usage, preferred=None):
    """Chooses from unused penalties first, then least-used penalties."""
    import random

    unique_penalties = list(dict.fromkeys(penalties))
    if not unique_penalties:
        return None

    preferred = [penalty for penalty in (preferred or []) if penalty in unique_penalties]
    if preferred:
        return random.choice(preferred)

    by_penalty = penalty_usage.get("by_penalty", {})
    unused = [penalty for penalty in unique_penalties if not by_penalty.get(penalty, 0)]
    candidates = unused or [
        penalty
        for penalty in unique_penalties
        if by_penalty.get(penalty, 0) == min(by_penalty.get(item, 0) for item in unique_penalties)
    ]
    return random.choice(candidates)


def normalize_penalty_obligations(usage, day_number, all_scheduled_days):
    """Converts legacy one-per-day records to typed obligations."""
    if not isinstance(usage, dict):
        return []
    obligations = usage.get("penalties")
    if isinstance(obligations, list):
        return [item for item in obligations if isinstance(item, dict)]
    legacy_penalty = usage.get("penalty")
    if not legacy_penalty:
        return []
    legacy_type = (
        "scheduled"
        if day_number in all_scheduled_days
        else "missed_day"
    )
    return [{
        "type": legacy_type,
        "penalty": legacy_penalty,
        "timestamp": usage.get("timestamp"),
        "completed_at": usage.get("completed_at")
    }]


def get_all_scheduled_days(data):
    schedules = data.get("vault", {}).get("weekly_penalty_schedules", {})
    return {
        day_number
        for scheduled_days in schedules.values()
        for day_number in scheduled_days
    }


def get_deferred_penalties(data=None):
    data = data or load_data()
    return data.get("vault", {}).get("deferred_penalties", {})


def ensure_day_penalty_obligations(day_number, required_types, current_day, weekly_penalty_days, carried_penalties):
    """Adds every missing typed obligation for a vault day."""
    data = load_data()
    vault = data.setdefault("vault", {})
    usage = vault.setdefault("penalty_usage", {"by_day": {}, "by_penalty": {}})
    day_key = str(day_number)
    existing_usage = usage.get("by_day", {}).get(day_key, {})
    all_scheduled_days = get_all_scheduled_days(data)
    obligations = normalize_penalty_obligations(existing_usage, day_number, all_scheduled_days)
    existing_types = {item.get("type") for item in obligations}
    existing_texts = {item.get("penalty") for item in obligations}
    penalties = load_json(PENALTIES_FILE, ["You owe me a hug."])

    for penalty_type in required_types:
        if penalty_type in existing_types:
            continue
        preferred = carried_penalties if penalty_type == "scheduled" else []
        available = [item for item in penalties if item not in existing_texts]
        selected = choose_penalty(
            available or penalties,
            usage,
            preferred=preferred
        )
        if selected is None:
            return None
        legacy_type = (
            "scheduled"
            if day_number in all_scheduled_days
            else "missed_day"
        )
        record_penalty_usage(
            day_number,
            selected,
            penalty_type=penalty_type,
            legacy_type=legacy_type
        )
        existing_texts.add(selected)
        existing_types.add(penalty_type)
        if penalty_type == "scheduled" and selected in carried_penalties:
            def remove_carried(data):
                carryover_vault = data.get("vault", {})
                remaining = carryover_vault.get("carried_weekly_penalties", [])
                if selected in remaining:
                    remaining.remove(selected)
                    carryover_vault["carried_weekly_penalties"] = remaining
                return data
            update_data(remove_carried)

    refreshed = load_data().get("vault", {}).get("penalty_usage", {}).get("by_day", {}).get(day_key, {})
    return normalize_penalty_obligations(
        refreshed,
        day_number,
        all_scheduled_days
    )


def get_vault_unlock_state():
    return {}, True, VAULT_UNLOCK_AT, datetime.now()


# --- CORE ROUTES ---

@app.route('/')
def index():
    if session.get('authenticated'):
        return redirect(url_for('dashboard'))
    return render_template('index.html', error=None)

@app.route('/verify_code', methods=['POST'])
def verify_code():
    entered_code = request.form.get('code', '').strip()
    login_method = request.form.get("login_method", "pin")
    if login_method not in {"pin", "backup"}:
        return render_template(
            "index.html",
            error="Choose a valid login method.",
            login_method="pin"
        ), 400

    client_id = request.remote_addr or "unknown"
    retry_after = get_login_lockout_seconds(client_id)
    if retry_after:
        response = app.make_response((
            render_template(
                "index.html",
                error="Too many failed attempts. Please try again in 15 minutes.",
                login_method=login_method
            ),
            429
        ))
        response.headers["Retry-After"] = str(retry_after)
        return response

    if login_method == "pin":
        if not LOGIN_PIN:
            return render_template(
                "index.html",
                error="PIN login is not configured. Use the backup code.",
                login_method="pin"
            ), 503
        is_valid = (
            re.fullmatch(r"[0-9]{6}", entered_code) is not None
            and hmac.compare_digest(entered_code, LOGIN_PIN)
        )
    else:
        her_name = "Shanthi"
        her_birth_date = "26"
        star_sign = "Sagittarius"
        expected_code = her_name[:4].capitalize() + her_birth_date + star_sign[0].upper()
        is_valid = hmac.compare_digest(entered_code, expected_code)

    if is_valid:
        clear_login_attempts(client_id)
        session.clear()
        session.permanent = True
        session["authenticated"] = True
        send_notification_email("Login successful 🗝️", "The correct login credential was entered.")
        return render_template("index.html", login_success=True)

    retry_after = record_failed_login(client_id)
    if retry_after:
        send_notification_email(
            "Login temporarily locked 🔒",
            "Login was temporarily locked after repeated failed attempts."
        )
        response = app.make_response((
            render_template(
                "index.html",
                error="Too many failed attempts. Please try again in 15 minutes.",
                login_method=login_method
            ),
            429
        ))
        response.headers["Retry-After"] = str(retry_after)
        return response

    error = "Incorrect PIN." if login_method == "pin" else "Incorrect backup code."
    return render_template(
        "index.html",
        error=error,
        login_method=login_method
    )

@app.route('/dashboard')
def dashboard():
    if not session.get("authenticated"):
        return redirect(url_for("index"))
    return render_template("dashboard.html")


# --- THE VAULT LOGIC ---

@app.route('/vault')
def vault():
    if not session.get("authenticated"):
        return redirect(url_for("index"))
    
    vault_data = get_progress().get("vault", None)
    
    if not vault_data:
        vault_data = init_vault()

    _, manually_unlocked, target_datetime, now = get_vault_unlock_state()
    weekly_penalty_days = ensure_weekly_penalty_schedule(target_datetime, now)
    is_countdown = not manually_unlocked and now < target_datetime

    if is_countdown:
        return render_template(
            "vault.html",
            is_countdown=True,
            target_datetime=target_datetime.strftime("%Y-%m-%dT%H:%M"),
            target_label=target_datetime.strftime("%B %d, %Y at %I:%M %p"),
            current_day=0,
            opened_days=[]
        )
    else:
        days_passed = (now - target_datetime).days
        current_day = days_passed + 1
        return render_template(
            "vault.html",
            is_countdown=False,
            target_datetime="",
            target_label="",
            current_day=current_day,
            opened_days=vault_data.get("opened_days", []),
            released_days=vault_data.get("released_days", []),
            weekly_penalty_days=weekly_penalty_days
        )

@app.route('/api/open_note', methods=['POST'])
def open_note():
    if not session.get("authenticated"):
        return {"status": "error", "message": "Unauthorized"}, 401
        
    _, manually_unlocked, target_datetime, now = get_vault_unlock_state()
    if not manually_unlocked and now < target_datetime:
        return {"status": "locked", "message": "The vault is still sealed! ⏳"}
        
    data = request.get_json(silent=True) or {}
    try:
        day_number = int(data.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400

    if day_number < 1 or day_number > 365:
        return {"status": "error", "message": "Day must be between 1 and 365"}, 400

    vault_data = get_progress().get("vault")
    if not vault_data:
        vault_data = init_vault()
    
    current_day = (now - target_datetime).days + 1
    opened_days = vault_data.get("opened_days", [])
    released_days = vault_data.get("released_days", [])
    weekly_penalty_days = ensure_weekly_penalty_schedule(target_datetime, now)
    vault_data = get_progress().get("vault", vault_data)

    if day_number > current_day:
        return {"status": "locked", "message": "No peeking! ⏳"}
    elif (
        (day_number < current_day or day_number in weekly_penalty_days)
        and day_number not in opened_days
        and day_number not in released_days
    ):
        required_types = []
        if day_number < current_day:
            required_types.append("missed_day")
        if day_number in weekly_penalty_days:
            required_types.append("scheduled")
        carried_penalties = (
            vault_data.get("carried_weekly_penalties", [])
            if day_number in weekly_penalty_days
            else []
        )
        obligations = ensure_day_penalty_obligations(
            day_number,
            required_types,
            current_day,
            weekly_penalty_days,
            carried_penalties
        )
        if obligations is None:
            return {"status": "error", "message": "No penalties have been configured."}, 400
        return {
            "status": "penalty",
            "penalties": [
                {
                    "type": item.get("type"),
                    "penalty": item.get("penalty"),
                    "completed": bool(item.get("completed_at"))
                }
                for item in obligations
                if item.get("type") in required_types
            ]
        }
    else:
        open_vault_day(day_number) 
        note_content = get_vault_note(day_number)
        
        if day_number not in opened_days:
            send_notification_email(
                "Vault Opened 💌",
                f"She opened her note for Day {day_number}:\n\n{note_content}"
            )
            
        date_label = (
            target_datetime + timedelta(days=day_number - 1)
        ).strftime("%A, %B %d, %Y")
        return {
            "status": "success",
            "note": note_content,
            "date_label": date_label
        }

@app.route('/api/pay_penalty', methods=['POST'])
def pay_penalty():
    if not session.get("authenticated"):
        return {"status": "error"}, 401

    _, manually_unlocked, target_datetime, now = get_vault_unlock_state()
    if not manually_unlocked and now < target_datetime:
        return {"status": "locked", "message": "The vault is still sealed! ⏳"}
        
    data = request.get_json(silent=True) or {}
    try:
        day_number = int(data.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400

    if day_number < 1 or day_number > 365:
        return {"status": "error", "message": "Day must be between 1 and 365"}, 400

    vault_data = get_progress().get("vault", {})
    opened_days = vault_data.get("opened_days", [])
    released_days = vault_data.get("released_days", [])
    if (
        day_number > (now - target_datetime).days + 1
        or day_number in opened_days
        or day_number in released_days
    ):
        return {"status": "error", "message": "This day is not awaiting a penalty release."}, 400

    usage = vault_data.get("penalty_usage", {}).get("by_day", {}).get(str(day_number))
    penalty_type = data.get("penalty_type")
    penalty_text = data.get("penalty")
    all_scheduled_days = get_all_scheduled_days(load_data())
    obligations = normalize_penalty_obligations(usage, day_number, all_scheduled_days)
    obligation = next(
        (
            item
            for item in obligations
            if item.get("type") == penalty_type
            and item.get("penalty") == penalty_text
        ),
        None
    )
    if not obligation:
        return {"status": "error", "message": "The assigned penalty could not be verified."}, 400

    if not mark_penalty_completed(day_number, penalty_type, penalty_text):
        return {"status": "error", "message": "The assigned penalty could not be recorded."}, 400

    deferred_key = f"{day_number}:{penalty_type}"
    deferred = get_deferred_penalties()
    if deferred.get(deferred_key):
        now_iso = datetime.now().isoformat()
        def sync_deferred(progress_data):
            record = (
                progress_data.setdefault("vault", {})
                .setdefault("deferred_penalties", {})
                .get(deferred_key)
            )
            if record:
                record["user_reported_completed_at"] = now_iso
                record["status"] = "waiting_admin"
                record["admin_decision_at"] = None
            return progress_data
        update_data(sync_deferred)

    refreshed_usage = (
        load_data()
        .get("vault", {})
        .get("penalty_usage", {})
        .get("by_day", {})
        .get(str(day_number), {})
    )
    refreshed_obligations = normalize_penalty_obligations(
        refreshed_usage,
        day_number,
        all_scheduled_days
    )
    required_types = []
    if day_number < (now - target_datetime).days + 1:
        required_types.append("missed_day")
    if day_number in ensure_weekly_penalty_schedule(target_datetime, now):
        required_types.append("scheduled")
    remaining = [
        item
        for item in refreshed_obligations
        if item.get("type") in required_types
        and not item.get("completed_at")
    ]
    send_notification_email(
        "Penalty Completed — Awaiting Release",
        f"She reported completing the {penalty_type} penalty for Day {day_number}. The day is waiting for your release."
    )
    return {
        "status": "pending_approval",
        "message": (
            f"Day {day_number} is still locked until Arvi releases it."
            if not remaining
            else "This penalty is confirmed. The other required penalty still needs completion."
        )
    }


@app.route('/api/defer_penalty_completed', methods=['POST'])
def defer_penalty_completed():
    if not session.get("authenticated"):
        return {"status": "error"}, 401
    data = request.get_json(silent=True) or {}
    try:
        day_number = int(data.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400
    penalty_type = data.get("penalty_type")
    penalty_text = data.get("penalty")
    key = f"{day_number}:{penalty_type}"
    deferred = get_deferred_penalties()
    item = deferred.get(key)
    if (
        not item
        or item.get("penalty") != penalty_text
        or item.get("status") == "approved"
        or item.get("status") == "waiting_admin"
    ):
        return {"status": "error", "message": "Deferred penalty could not be verified."}, 400
    now_iso = datetime.now().isoformat()

    def update(progress_data):
        vault = progress_data.setdefault("vault", {})
        records = vault.setdefault("deferred_penalties", {})
        record = records.get(key)
        if not record:
            return progress_data
        record["user_reported_completed_at"] = now_iso
        record["status"] = "waiting_admin"
        record["admin_decision_at"] = None
        return progress_data
    update_data(update)
    return {
        "status": "pending_admin",
        "message": "Completion reported. Arvi must approve it."
    }

# --- ADMIN DASHBOARD ---

@app.route('/admin')
def admin():
    if session.get("admin_authenticated"):
        return redirect(url_for("admin_dashboard"))
    return render_template("admin_login.html")


@app.route('/admin/dashboard')
def admin_dashboard():
    if not session.get("admin_authenticated"):
        return redirect(url_for("admin"))

    # Load your notes (keeping the variable name matching the HTML template)
    vault_notes = load_json(NOTES_FILE, {})
    penalties = load_json(PENALTIES_FILE, ["You owe me a 10-minute head massage."])
    progress = get_progress()
    _, _, target_datetime, now = get_vault_unlock_state()
    vault_data = progress.get("vault", {})
    weekly_penalty_days = ensure_weekly_penalty_schedule(target_datetime, now)
    penalty_usage = vault_data.get("penalty_usage", {"by_day": {}, "by_penalty": {}})
    current_day = (now - target_datetime).days + 1
    penalty_waiting_days = set(range(1, min(current_day, 366))) | set(weekly_penalty_days)
    missed_vault_days = []
    for day in sorted(penalty_waiting_days):
        if (
            day in vault_data.get("opened_days", [])
            or day in vault_data.get("released_days", [])
            or day > current_day
            or not (day < current_day or day in weekly_penalty_days)
        ):
            continue
        usage = penalty_usage.get("by_day", {}).get(str(day), {})
        all_scheduled_days = get_all_scheduled_days(load_data())
        obligations = normalize_penalty_obligations(usage, day, all_scheduled_days)
        required_types = []
        if day < current_day:
            required_types.append("missed_day")
        if day in weekly_penalty_days:
            required_types.append("scheduled")
        completed_types = {
            item.get("type")
            for item in obligations
            if item.get("completed_at")
        }
        missed_vault_days.append({
            "day": day,
            "penalties": [
                item
                for item in obligations
                if item.get("type") in required_types
            ],
            "penalties_completed": set(required_types).issubset(completed_types),
            "completed_types": completed_types
        })
    
    # Pass vault_notes instead of notes
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0
    )
    week_end = week_start + timedelta(days=6)
    scheduled_week_days = [
        {
            "day": day_number,
            "date_label": (
                target_datetime + timedelta(days=day_number - 1)
            ).strftime("%A, %B %d, %Y")
        }
        for day_number in weekly_penalty_days
    ]
    week_calendar_days = []
    for offset in range(7):
        date = week_start.date() + timedelta(days=offset)
        day_number = (date - target_datetime.date()).days + 1
        week_calendar_days.append({
            "weekday": date.strftime("%A"),
            "date_label": date.strftime("%B %d"),
            "day": day_number if day_number >= 1 else None,
            "scheduled": day_number in weekly_penalty_days
        })
    return render_template(
        'admin_dashboard.html',
        vault_notes=vault_notes,
        penalties=penalties,
        progress=progress,
        penalty_usage=penalty_usage,
        missed_vault_days=missed_vault_days,
        weekly_schedule_paused=vault_data.get("weekly_schedule_paused", False),
        current_day=current_day,
        weekly_penalty_days=weekly_penalty_days,
        scheduled_week_label=(
            f"{week_start.strftime('%B %d')} – {week_end.strftime('%B %d, %Y')}"
        ),
        scheduled_week_days=scheduled_week_days,
        week_calendar_days=week_calendar_days,
        deferred_penalties=sorted(
            get_deferred_penalties().values(),
            key=lambda item: item.get("deferred_at", ""),
            reverse=True
        )
    )


@app.route('/admin/login', methods=['POST'])
def admin_login():
    req = request.get_json(silent=True) or request.form
    entered_pin = str(req.get("pin", "")).strip()
    client_id = f"admin:{request.remote_addr or 'unknown'}"
    retry_after = get_login_lockout_seconds(client_id)
    if retry_after:
        return {"status": "error", "message": "Too many attempts. Try again later."}, 429
    if not re.fullmatch(r"[0-9]{6}", entered_pin):
        return {"status": "error", "message": "Enter a 6-digit PIN."}, 400
    expected_hash = get_admin_pin_hash()
    entered_hash = hashlib.sha256(entered_pin.encode()).hexdigest()
    if not hmac.compare_digest(entered_hash, expected_hash):
        retry_after = record_failed_login(client_id)
        if retry_after:
            return {"status": "error", "message": "Too many attempts. Try again later."}, 429
        return {"status": "error", "message": "Incorrect PIN."}, 401
    clear_login_attempts(client_id)
    session.clear()
    session.permanent = True
    session["admin_authenticated"] = True
    return {"status": "success", "redirect": url_for("admin_dashboard")}


@app.route('/admin/forgot', methods=['POST'])
def admin_forgot():
    req = request.get_json(silent=True) or request.form
    if str(req.get("confirm", "")).strip().lower() != "yes":
        return {"status": "error", "message": "Confirm the reset request."}, 400
    code = create_admin_reset_code()
    send_notification_email(
        "Admin PIN reset code",
        f"Your admin PIN reset code is {code}. It expires in 10 minutes."
    )
    return {
        "status": "success",
        "message": "If the configured admin email is available, a reset code has been sent."
    }


@app.route('/admin/reset', methods=['POST'])
def admin_reset():
    req = request.get_json(silent=True) or request.form
    code = str(req.get("code", "")).strip()
    new_pin = str(req.get("new_pin", "")).strip()
    if not re.fullmatch(r"[0-9]{6}", code):
        return {"status": "error", "message": "Enter the 6-digit reset code."}, 400
    if not re.fullmatch(r"[0-9]{6}", new_pin):
        return {"status": "error", "message": "Enter a new 6-digit PIN."}, 400
    if not consume_admin_reset_code(code):
        return {"status": "error", "message": "The reset code is invalid or expired."}, 400
    save_admin_pin(new_pin)
    return {"status": "success", "message": "Admin PIN updated."}


@app.route('/admin/logout')
def admin_logout():
    session.pop("admin_authenticated", None)
    return redirect(url_for("admin"))


@app.route('/admin/api/reset', methods=['POST'])
def admin_reset_api():
    if not session.get("admin_authenticated"):
        return {"status": "error"}, 401
        
    req = request.get_json(silent=True) or {}
    reset_type = req.get("type")
    if reset_type == "master":
        reset_progress()
        send_notification_email("Admin Action 🚨", "Master Reset triggered. All data wiped.")
    elif reset_type == "proposal":
        def update(data):
            if "started" in data:
                del data["started"]
            if data.get("last_page", {}).get("value") not in ["vault", "dashboard"]:
                data["last_page"] = {
                    "value": "dashboard",
                    "timestamp": datetime.now().isoformat()
                }
            return data
        update_data(update)
        send_notification_email("Admin Action 🚨", "Proposal progress reset.")
    elif reset_type == "vault":
        def update(data):
            if "vault" in data:
                del data["vault"]
            return data
        update_data(update)
        send_notification_email("Admin Action 🚨", "Vault progress reset.")
    else:
        return {"status": "error", "message": "Unknown reset type."}, 400

    return {"status": "success"}


@app.route('/admin/api/defer', methods=['POST'])
def admin_defer_penalty():
    if not session.get("admin_authenticated"):
        return {"status": "error"}, 401
    req = request.get_json(silent=True) or {}
    try:
        day_number = int(req.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400
    if day_number < 1 or day_number > 365:
        return {"status": "error", "message": "Invalid day"}, 400
    _, _, target_datetime, now = get_vault_unlock_state()
    current_day = (now - target_datetime).days + 1
    if day_number > current_day:
        return {"status": "error", "message": "Only available days can be deferred."}, 400
    vault_data = get_progress().get("vault", {})
    if (
        day_number in vault_data.get("opened_days", [])
        or day_number in vault_data.get("released_days", [])
    ):
        return {"status": "error", "message": "This day is already open or released."}, 400
    penalty_type = req.get("penalty_type")
    penalty_text = req.get("penalty")
    release_now = req.get("release_now")
    if penalty_type not in {"missed_day", "scheduled"}:
        return {"status": "error", "message": "Invalid penalty type"}, 400
    if not isinstance(release_now, bool):
        return {"status": "error", "message": "Choose release now or keep locked."}, 400
    key = f"{day_number}:{penalty_type}"
    progress = get_progress()
    usage = progress.get("vault", {}).get("penalty_usage", {}).get("by_day", {}).get(str(day_number), {})
    obligations = normalize_penalty_obligations(
        usage,
        day_number,
        get_all_scheduled_days(progress)
    )
    obligation = next(
        (
            item
            for item in obligations
            if item.get("type") == penalty_type
            and item.get("penalty") == penalty_text
        ),
        None
    )
    if not obligation or obligation.get("completed_at"):
        return {"status": "error", "message": "This penalty cannot be deferred."}, 400
    deferred_at = datetime.now().isoformat()

    def update(progress_data):
        vault = progress_data.setdefault("vault", {})
        records = vault.setdefault("deferred_penalties", {})
        records[key] = {
            "day": day_number,
            "penalty_type": penalty_type,
            "penalty": penalty_text,
            "deferred_at": deferred_at,
            "release_now": release_now,
            "status": "waiting_for_user",
            "user_reported_completed_at": None,
            "admin_decision_at": None
        }
        return progress_data
    update_data(update)
    if release_now:
        release_vault_day(day_number)
    return {"status": "success"}


@app.route('/admin/api/deferred/approve', methods=['POST'])
def admin_approve_deferred():
    if not session.get("admin_authenticated"):
        return {"status": "error"}, 401
    req = request.get_json(silent=True) or {}
    try:
        day_number = int(req.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400
    penalty_type = req.get("penalty_type")
    key = f"{day_number}:{penalty_type}"
    deferred = get_deferred_penalties()
    item = deferred.get(key)
    if not item or not item.get("user_reported_completed_at"):
        return {"status": "error", "message": "The user has not reported completion."}, 400
    if not mark_penalty_completed(day_number, penalty_type, item.get("penalty")):
        return {"status": "error", "message": "Completion could not be recorded."}, 400
    if not item.get("release_now"):
        _, _, target_datetime, now = get_vault_unlock_state()
        current_day = (now - target_datetime).days + 1
        weekly_penalty_days = ensure_weekly_penalty_schedule(target_datetime, now)
        required_types = []
        if day_number < current_day:
            required_types.append("missed_day")
        if day_number in weekly_penalty_days:
            required_types.append("scheduled")
        usage = (
            get_progress()
            .get("vault", {})
            .get("penalty_usage", {})
            .get("by_day", {})
            .get(str(day_number), {})
        )
        obligations = normalize_penalty_obligations(
            usage,
            day_number,
            get_all_scheduled_days(get_progress())
        )
        completed_types = {
            obligation.get("type")
            for obligation in obligations
            if obligation.get("completed_at")
        }
        if set(required_types).issubset(completed_types):
            release_vault_day(day_number)

    def update(progress_data):
        records = progress_data.setdefault("vault", {}).setdefault("deferred_penalties", {})
        record = records.get(key)
        if record:
            record["status"] = "approved"
            record["admin_decision_at"] = datetime.now().isoformat()
        return progress_data
    update_data(update)
    return {"status": "success"}


@app.route('/admin/api/deferred/fix-past-release', methods=['POST'])
def admin_fix_past_release():
    if not session.get("admin_authenticated"):
        return {"status": "error"}, 401
    req = request.get_json(silent=True) or {}
    try:
        day_number = int(req.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400
    penalty_type = req.get("penalty_type")
    penalty_text = req.get("penalty")
    release_now = req.get("release_now")
    if day_number < 1 or day_number > 365:
        return {"status": "error", "message": "Invalid day"}, 400
    if penalty_type not in {"missed_day", "scheduled"}:
        return {"status": "error", "message": "Invalid penalty type"}, 400
    if not isinstance(release_now, bool):
        return {"status": "error", "message": "Choose release now or keep locked."}, 400
    progress = get_progress()
    vault_data = progress.get("vault", {})
    if (
        day_number in vault_data.get("opened_days", [])
        and not release_now
    ):
        return {
            "status": "error",
            "message": "An opened day cannot be locked again."
        }, 400
    if day_number not in vault_data.get("released_days", []):
        return {"status": "error", "message": "This day was not released."}, 400
    usage = vault_data.get("penalty_usage", {}).get("by_day", {}).get(str(day_number), {})
    obligations = normalize_penalty_obligations(
        usage,
        day_number,
        get_all_scheduled_days(progress)
    )
    obligation = next(
        (
            item
            for item in obligations
            if item.get("type") == penalty_type
            and item.get("penalty") == penalty_text
        ),
        None
    )
    if not obligation:
        return {"status": "error", "message": "The assigned penalty could not be verified."}, 400
    key = f"{day_number}:{penalty_type}"
    deferred_at = datetime.now().isoformat()

    def update(progress_data):
        vault = progress_data.setdefault("vault", {})
        records = vault.setdefault("deferred_penalties", {})
        records[key] = {
            "day": day_number,
            "penalty_type": penalty_type,
            "penalty": penalty_text,
            "deferred_at": deferred_at,
            "release_now": release_now,
            "status": "waiting_for_user",
            "user_reported_completed_at": None,
            "admin_decision_at": None,
            "past_release_fixed": True
        }
        if not release_now:
            released_days = vault.setdefault("released_days", [])
            if day_number in released_days:
                released_days.remove(day_number)
        return progress_data
    update_data(update)
    return {"status": "success"}


@app.route('/admin/api/deferred/reject', methods=['POST'])
def admin_reject_deferred():
    if not session.get("admin_authenticated"):
        return {"status": "error"}, 401
    req = request.get_json(silent=True) or {}
    try:
        day_number = int(req.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400
    key = f"{day_number}:{req.get('penalty_type')}"
    deferred = get_deferred_penalties()
    if not deferred.get(key):
        return {"status": "error", "message": "Deferred penalty not found."}, 400

    def update(progress_data):
        record = progress_data.setdefault("vault", {}).setdefault(
            "deferred_penalties", {}
        ).get(key)
        if record:
            record["status"] = "rejected"
            record["admin_decision_at"] = datetime.now().isoformat()
        return progress_data
    update_data(update)
    return {"status": "success"}


@app.route('/admin/api/deferred/user-told-me', methods=['POST'])
def admin_user_told_me_deferred():
    if not session.get("admin_authenticated"):
        return {"status": "error"}, 401
    req = request.get_json(silent=True) or {}
    try:
        day_number = int(req.get("day"))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Invalid day"}, 400
    key = f"{day_number}:{req.get('penalty_type')}"
    deferred = get_deferred_penalties()
    item = deferred.get(key)
    if not item:
        return {"status": "error", "message": "Deferred penalty not found."}, 400
    if item.get("status") == "approved":
        return {"status": "error", "message": "This deferred penalty is already approved."}, 400

    def update(progress_data):
        record = (
            progress_data.setdefault("vault", {})
            .setdefault("deferred_penalties", {})
            .get(key)
        )
        if record:
            record["user_reported_completed_at"] = datetime.now().isoformat()
            record["status"] = "waiting_admin"
            record["admin_decision_at"] = None
        return progress_data
    update_data(update)
    return {"status": "success"}

@app.route('/admin/api/update', methods=['POST'])
def admin_update_api():
    if not session.get("admin_authenticated"):
        return {"status": "error"}, 401
        
    req = request.get_json(silent=True) or {}
    update_type = req.get("type")
    
    if update_type == "weekly_schedule_paused":
        paused = req.get("paused")
        if not isinstance(paused, bool):
            return {"status": "error", "message": "Choose whether weekly penalties are paused."}, 400
        def update(data):
            vault = data.setdefault("vault", {})
            vault["weekly_schedule_paused"] = paused
            return data
        update_data(update)
    elif update_type == "penalties":
        save_json(PENALTIES_FILE, req.get("data", []))
    elif update_type == "note":
        notes = load_json(NOTES_FILE, {})
        notes[str(req.get("day"))] = req.get("text")
        save_json(NOTES_FILE, notes)
    elif update_type == "vault_notes":
        # ADDED: This catches the "Save All Notes" payload from the new HTML
        save_json(NOTES_FILE, req.get("data", {}))
    elif update_type == "release_vault_day":
        try:
            day_number = int(req.get("day"))
        except (TypeError, ValueError):
            return {"status": "error", "message": "Choose a valid vault day."}, 400

        if day_number < 1 or day_number > 365:
            return {"status": "error", "message": "Day must be between 1 and 365."}, 400

        progress = get_progress()
        vault_data = progress.get("vault", {})
        if (
            day_number in vault_data.get("opened_days", [])
            or day_number in vault_data.get("released_days", [])
        ):
            return {"status": "success"}

        _, manually_unlocked, target_datetime, now = get_vault_unlock_state()
        if not manually_unlocked and now < target_datetime:
            return {"status": "error", "message": "The vault is still sealed."}, 400

        current_day = (now - target_datetime).days + 1
        if day_number > current_day:
            return {"status": "error", "message": "Only available days can be released."}, 400

        usage = vault_data.get("penalty_usage", {}).get("by_day", {}).get(str(day_number))
        weekly_penalty_days = ensure_weekly_penalty_schedule(target_datetime, now)
        required_types = []
        if day_number < current_day:
            required_types.append("missed_day")
        if day_number in weekly_penalty_days:
            required_types.append("scheduled")
        all_scheduled_days = get_all_scheduled_days(load_data())
        obligations = normalize_penalty_obligations(usage, day_number, all_scheduled_days)
        completed_types = {
            item.get("type")
            for item in obligations
            if item.get("completed_at")
        }
        if not required_types or not set(required_types).issubset(completed_types):
            return {"status": "error", "message": "All required penalties must be completed before release."}, 400

        release_vault_day(day_number)
        send_notification_email(
            "Vault Day Released 💌",
            f"You released Day {day_number} after the penalty was completed. The note has not been opened yet."
        )
        
    return {"status": "success"}
# --- THE ORIGINAL PROPOSAL JOURNEY ---

@app.route('/ask_continue')
def ask_continue():
    if not session.get("authenticated"):
        return redirect(url_for("index"))

    progress = get_progress()
    if not progress.get("started"):
        set_progress("started", True)
        return redirect(url_for('puzzle'))
    
    return render_template("continue_or_reset.html")

@app.route('/continue_journey')
def continue_journey():
    if not session.get("authenticated"):
        return redirect(url_for("index"))
    progress = get_progress()
    last_page = progress.get("last_page", {}).get("value", "puzzle")
    send_notification_email("She continued the journey 🌸", f"She chose to continue from where she left off: {last_page}")
    try:
        return redirect(url_for(last_page))
    except:
        return redirect(url_for("puzzle"))

@app.route('/reset_journey')
def reset_journey():
    if not session.get("authenticated"):
        return redirect(url_for("index"))
    
    # Only reset the proposal part, keep the dashboard as last page
    data = get_progress()
    if "started" in data: del data["started"]
    set_progress("last_page", "puzzle")
    set_progress("started", True)
    
    send_notification_email("She reset the journey 🧼", "She chose to start over from the beginning.")
    return redirect(url_for('puzzle'))

@app.route('/puzzle')
def puzzle():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    return render_template('puzzle.html')

@app.route('/puzzle_complete', methods=["POST"])
def puzzle_complete():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    set_progress("last_page", "gallery")
    send_notification_email("Puzzle Completed 🧩", "She completed the puzzle.")
    return '', 204

@app.route('/gallery')
def gallery():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    if not is_page_allowed("gallery"):
        return redirect(url_for('puzzle'))
    set_progress("last_page", "gallery")
    return render_template('gallery.html')

@app.route('/go_to_name_guess', methods=["POST"])
def go_to_name_guess():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    if not is_page_allowed("name_guess"):
        return redirect(url_for('gallery'))
    set_progress("last_page", "name_guess")
    return redirect(url_for('name_guess'))

@app.route('/name_guess', methods=["GET", "POST"])
def name_guess():
    if not session.get("authenticated"):
        return redirect(url_for("index"))

    if "name_guess_attempts" not in session:
        session["name_guess_attempts"] = 0

    attempts = session["name_guess_attempts"]
    error_msg = None

    if request.method == "POST":
        guessed_name = ""
        attempts += 1
        session["name_guess_attempts"] = attempts

        # Handling different input forms
        if attempts == 1:
            guessed_name = request.form.get("guessed_name", "").strip().lower()
        else:
            parts = []
            for i in range(1, 9):
                char = request.form.get(f"char{i}", "")
                parts.append(char.lower())
            guessed_name = "".join(parts).strip()

        nickname_pattern = r"^arvii*$"
        valid_names = {"aravind", "arvind", "aravinth", "arvinth"}

        if re.match(nickname_pattern, guessed_name) or guessed_name in valid_names:
            send_notification_email("Name Guess Cracked 💡", f"She guessed your name as '{guessed_name}'")
            set_progress("last_page", "name_guess")
            session.pop("name_guess_attempts", None)
            return redirect(url_for("poem"))
        elif attempts >= 3:
            send_notification_email("Auto-Skipped After 3 Guesses 🔄", f"She tried 3 times. Skipping name guess. \n Attempt {attempts}: '{guessed_name}'")
            set_progress("last_page", "name_guess")
            session.pop("name_guess_attempts", None)
            return redirect(url_for("poem"))
        else:
            send_notification_email("Wrong Name Guess ❌", f"Attempt {attempts}: '{guessed_name}'")
            error_msg = f"That's not it 😅. Try again! ({attempts} / 3)"

    return render_template("name_guess.html", error=error_msg)

@app.route('/go_to_poem', methods=["POST"])
def go_to_poem():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    if not is_page_allowed("poem"):
        return redirect(url_for('name_guess'))
    set_progress("last_page", "poem")
    return redirect(url_for('poem'))

@app.route('/poem')
def poem():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    if not is_page_allowed("poem"):
        return redirect(url_for('name_guess'))
    set_progress("last_page", "video")
    return render_template('poem.html')

@app.route('/go_to_video', methods=["POST"])
def go_to_video():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    if not is_page_allowed("video"):
        return redirect(url_for('poem'))
    set_progress("last_page", "video")
    send_notification_email("Redirect to Video 🎬","")
    return redirect(url_for('video'))

@app.route('/video', methods=["GET", "POST"])
def video():
    if not session.get('authenticated'):
        return redirect(url_for('index'))
    if not is_page_allowed("video"):
        return redirect(url_for('poem'))
    set_progress("last_page", "video")
    return render_template('video.html')

@app.route('/video/<token>', methods=["GET", "POST"])
def video_private(token):
    if token == "262921":
        return render_template('video_private.html')
    return "Unauthorized - Private Page", 403

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

def is_page_allowed(current_page):
    progress = get_progress()
    last_page = progress.get("last_page", {}).get("value", None)
    
    if not last_page:
        return current_page == "puzzle" 

    try:
        last_index = JOURNEY_ORDER.index(last_page)
        current_index = JOURNEY_ORDER.index(current_page)
        return current_index <= last_index + 1
    except ValueError:
        return False

if __name__ == '__main__':
    app.run(debug=True, host="0.0.0.0")