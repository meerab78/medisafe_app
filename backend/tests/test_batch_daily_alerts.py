from datetime import datetime, time, timezone

from app.database.connection import get_db
from app.main import app
from app.services import job_service
from app.services.notification_service import is_in_quiet_hours
from app.utils.timezone_util import get_today_for_timezone, get_zone

REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"
SETTINGS_URL = "/settings"


def get_headers_for(client, email, full_name="Test User"):
    user_data = {
        "full_name": full_name,
        "email": email,
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    client.post(REGISTER_URL, json=user_data)
    response = client.post(LOGIN_URL, json={"email": email, "password": "test12345"})
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def add_med(client, headers, name, stock):
    body = {
        "name": name,
        "dosage": "100 mg",
        "medication_type": "pill",
        "stock_quantity": stock,
        "schedule": {
            "schedule_type": "daily",
            "times": [{"time_of_day": "23:59", "dose_amount": 1}],
        },
    }
    client.post("/medications/with-schedule", json=body, headers=headers)


def karachi_time_today(hour, minute=0):
    # A moment today, at this clock time in Karachi, as UTC
    today = get_today_for_timezone("Asia/Karachi")
    local_time = datetime.combine(today, time(hour, minute), tzinfo=get_zone("Asia/Karachi"))
    return local_time.astimezone(timezone.utc)


def run_daily_alerts(now):
    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    result = job_service.run_daily_alerts(db, now)
    db_generator.close()
    return result


def settings_body(refill_alerts=True, **extra):
    body = {
        "reminders_enabled": True,
        "snooze_minutes": 10,
        "refill_alerts_enabled": refill_alerts,
    }
    for key in extra:
        body[key] = extra[key]
    return body


# ---------------- Low-stock reminder ----------------


def test_low_stock_reminder_is_sent_once_a_day(client):
    headers = get_headers_for(client, "test@example.com")
    add_med(client, headers, "Low Med", stock=2)

    low_stock, summaries = run_daily_alerts(karachi_time_today(10))
    assert low_stock == 1

    # A second run on the same day sends nothing
    low_stock, summaries = run_daily_alerts(karachi_time_today(11))
    assert low_stock == 0


def test_no_low_stock_reminder_before_nine(client):
    headers = get_headers_for(client, "test@example.com")
    add_med(client, headers, "Low Med", stock=2)

    low_stock, summaries = run_daily_alerts(karachi_time_today(8))

    assert low_stock == 0


def test_no_low_stock_reminder_when_switched_off(client):
    headers = get_headers_for(client, "test@example.com")
    add_med(client, headers, "Low Med", stock=2)
    client.put(SETTINGS_URL, json=settings_body(refill_alerts=False), headers=headers)

    low_stock, summaries = run_daily_alerts(karachi_time_today(10))

    assert low_stock == 0


def test_low_stock_text_hides_names_when_asked():
    assert job_service.make_low_stock_body([1, 2], False) == "2 medicines are running low"


# ---------------- Caregiver summary ----------------


def test_caregiver_summary_is_sent_once_at_night(client):
    patient_headers = get_headers_for(client, "test@example.com", "Ayesha")
    caregiver_headers = get_headers_for(client, "caregiver@example.com", "Care Giver")

    code = client.post("/caregivers/invite-code", json={}, headers=patient_headers)
    code_text = code.json()["data"]["code"]
    client.post("/caregivers/join", json={"code": code_text}, headers=caregiver_headers)

    add_med(client, patient_headers, "Summary Med", stock=20)
    client.get("/doses/today", headers=patient_headers)

    low_stock, summaries = run_daily_alerts(karachi_time_today(21, 30))
    assert summaries == 1

    low_stock, summaries = run_daily_alerts(karachi_time_today(22))
    assert summaries == 0


def test_no_summary_without_caregiver(client):
    headers = get_headers_for(client, "test@example.com")
    add_med(client, headers, "Summary Med", stock=20)
    client.get("/doses/today", headers=headers)

    low_stock, summaries = run_daily_alerts(karachi_time_today(21, 30))

    assert summaries == 0


# ---------------- Quiet hours ----------------


def test_quiet_hours_can_be_set(client):
    headers = get_headers_for(client, "test@example.com")
    body = settings_body(quiet_hours_start="22:00", quiet_hours_end="07:00")
    response = client.put(SETTINGS_URL, json=body, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["quiet_hours_start"] == "22:00:00"
    assert data["quiet_hours_end"] == "07:00:00"


def test_old_body_keeps_quiet_hours_and_null_turns_them_off(client):
    headers = get_headers_for(client, "test@example.com")
    body = settings_body(quiet_hours_start="22:00", quiet_hours_end="07:00")
    client.put(SETTINGS_URL, json=body, headers=headers)

    # Old app: sends only the 3 old fields
    kept = client.put(SETTINGS_URL, json=settings_body(), headers=headers).json()["data"]
    assert kept["quiet_hours_start"] == "22:00:00"

    off_body = settings_body(quiet_hours_start=None, quiet_hours_end=None)
    off = client.put(SETTINGS_URL, json=off_body, headers=headers).json()["data"]
    assert off["quiet_hours_start"] is None
    assert off["quiet_hours_end"] is None


def test_only_start_fails(client):
    headers = get_headers_for(client, "test@example.com")
    body = settings_body(quiet_hours_start="22:00")
    response = client.put(SETTINGS_URL, json=body, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "Set both quiet hours start and end"


def test_quiet_hours_over_midnight_and_same_day():
    night_start = time(22, 0)
    night_end = time(7, 0)
    assert is_in_quiet_hours(time(23, 0), night_start, night_end) is True
    assert is_in_quiet_hours(time(6, 59), night_start, night_end) is True
    assert is_in_quiet_hours(time(7, 0), night_start, night_end) is False
    assert is_in_quiet_hours(time(12, 0), night_start, night_end) is False

    assert is_in_quiet_hours(time(14, 0), time(13, 0), time(15, 0)) is True
    assert is_in_quiet_hours(time(16, 0), time(13, 0), time(15, 0)) is False
    assert is_in_quiet_hours(time(14, 0), None, None) is False