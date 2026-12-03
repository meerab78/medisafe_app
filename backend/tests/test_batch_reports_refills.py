from datetime import datetime, timedelta, timezone

from app.database.connection import get_db
from app.main import app
from app.models.dose_log_model import DoseLog
from app.utils.timezone_util import get_today_for_timezone

REPORT_URL = "/reports/adherence"
LOW_STOCK_URL = "/refills/low-stock"
REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"


def get_auth_headers(client):
    user_data = {
        "full_name": "Test User",
        "email": "test@example.com",
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    client.post(REGISTER_URL, json=user_data)
    response = client.post(
        LOGIN_URL, json={"email": "test@example.com", "password": "test12345"}
    )
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def add_scheduled_med(client, headers, name, stock=10, times=None):
    if times is None:
        times = [{"time_of_day": "23:59", "dose_amount": 1}]
    body = {
        "name": name,
        "dosage": "100 mg",
        "medication_type": "pill",
        "stock_quantity": stock,
        "schedule": {"schedule_type": "daily", "times": times},
    }
    response = client.post("/medications/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def get_today_doses(client, headers):
    return client.get("/doses/today", headers=headers).json()["data"]["doses"]


def get_report(client, headers, params=None):
    return client.get(REPORT_URL, params=params, headers=headers).json()["data"]


def insert_dose(medication_id, days_ago, status_text):
    day = get_today_for_timezone("Asia/Karachi") - timedelta(days=days_ago)
    moment = datetime.now(timezone.utc) - timedelta(days=days_ago)
    taken_at = None
    if status_text == "taken":
        taken_at = moment

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    dose = DoseLog(
        medication_id=medication_id,
        schedule_time_id=None,
        scheduled_date=day,
        scheduled_at=moment,
        status=status_text,
        taken_at=taken_at,
    )
    db.add(dose)
    db.commit()
    db_generator.close()


# ---------------- By medication ----------------


def test_by_medication_shows_the_most_forgotten_first(client):
    headers = get_auth_headers(client)
    add_scheduled_med(client, headers, "Med A")
    add_scheduled_med(client, headers, "Med B")

    for dose in get_today_doses(client, headers):
        dose_url = "/doses/" + str(dose["id"])
        if dose["medication_name"] == "Med A":
            client.put(dose_url + "/take", headers=headers)
        else:
            client.put(dose_url + "/skip", headers=headers)

    data = get_report(client, headers, {"period": "day"})

    assert len(data["by_medication"]) == 2
    assert data["by_medication"][0]["medication_name"] == "Med B"
    assert data["by_medication"][0]["adherence_percent"] == 0.0
    assert data["by_medication"][1]["medication_name"] == "Med A"
    assert data["by_medication"][1]["adherence_percent"] == 100.0


# ---------------- Calendar month ----------------


def test_calendar_month_of_a_past_month(client):
    headers = get_auth_headers(client)
    params = {"period": "calendar_month", "end_date": "2026-11-15"}
    data = get_report(client, headers, params)

    assert data["period"] == "calendar_month"
    assert data["start_date"] == "2026-11-01"
    assert data["end_date"] == "2026-11-30"
    assert len(data["days"]) == 30


def test_calendar_month_stops_at_today(client):
    headers = get_auth_headers(client)
    today = get_today_for_timezone("Asia/Karachi")
    data = get_report(client, headers, {"period": "calendar_month"})

    assert data["start_date"] == today.replace(day=1).isoformat()
    assert data["end_date"] == today.isoformat()


def test_future_month_fails(client):
    headers = get_auth_headers(client)
    future_day = get_today_for_timezone("Asia/Karachi") + timedelta(days=40)
    params = {"period": "calendar_month", "end_date": future_day.isoformat()}
    response = client.get(REPORT_URL, params=params, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "Month cannot be in the future"


# ---------------- Streak ----------------


def test_streak_counts_days_with_all_doses_taken(client):
    headers = get_auth_headers(client)
    medication_id = add_scheduled_med(client, headers, "Streak Med")
    insert_dose(medication_id, 1, "taken")
    insert_dose(medication_id, 2, "taken")
    insert_dose(medication_id, 3, "missed")
    insert_dose(medication_id, 4, "taken")

    # Today's dose is pending, so today does not count yet
    today_doses = get_today_doses(client, headers)
    assert get_report(client, headers)["streak_days"] == 2

    client.put("/doses/" + str(today_doses[0]["id"]) + "/take", headers=headers)
    assert get_report(client, headers)["streak_days"] == 3


def test_skipped_dose_breaks_the_streak(client):
    headers = get_auth_headers(client)
    medication_id = add_scheduled_med(client, headers, "Streak Med")
    insert_dose(medication_id, 1, "skipped")
    insert_dose(medication_id, 2, "taken")
    get_today_doses(client, headers)

    assert get_report(client, headers)["streak_days"] == 0


def test_streak_without_medicines_is_zero(client):
    headers = get_auth_headers(client)
    data = get_report(client, headers)

    assert data["streak_days"] == 0
    assert data["by_medication"] == []


# ---------------- Refill note ----------------


def test_refill_with_note(client):
    headers = get_auth_headers(client)
    medication_id = add_scheduled_med(client, headers, "Refill Med", stock=5)
    refill_url = "/medications/" + str(medication_id) + "/refill"

    body = {"quantity_added": 30, "note": "  Fazal Din Pharmacy, Rs 450  "}
    response = client.post(refill_url, json=body, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 201
    assert data["note"] == "Fazal Din Pharmacy, Rs 450"
    assert data["stock_quantity"] == 35

    history_url = "/medications/" + str(medication_id) + "/refills"
    history = client.get(history_url, headers=headers).json()["data"]
    assert history["refills"][0]["note"] == "Fazal Din Pharmacy, Rs 450"


def test_refill_without_note(client):
    headers = get_auth_headers(client)
    medication_id = add_scheduled_med(client, headers, "Refill Med", stock=5)
    refill_url = "/medications/" + str(medication_id) + "/refill"

    response = client.post(refill_url, json={"quantity_added": 10}, headers=headers)

    assert response.status_code == 201
    assert response.json()["data"]["note"] is None


def test_too_long_note_fails(client):
    headers = get_auth_headers(client)
    medication_id = add_scheduled_med(client, headers, "Refill Med", stock=5)
    refill_url = "/medications/" + str(medication_id) + "/refill"

    body = {"quantity_added": 10, "note": "a" * 201}
    response = client.post(refill_url, json=body, headers=headers)

    assert response.status_code == 422


# ---------------- Low stock days left ----------------


def test_low_stock_has_days_left_and_most_urgent_first(client):
    headers = get_auth_headers(client)
    two_a_day = [
        {"time_of_day": "08:00", "dose_amount": 1},
        {"time_of_day": "20:00", "dose_amount": 1},
    ]
    # 4 tablets, 1 a day -> 4 days
    add_scheduled_med(client, headers, "Slow Med", stock=4)
    # 4 tablets, 2 a day -> 2 days
    add_scheduled_med(client, headers, "Fast Med", stock=4, times=two_a_day)
    # No schedule -> no days left
    body = {
        "name": "No Schedule Med",
        "dosage": "1 unit",
        "medication_type": "pill",
        "start_date": "2026-11-01",
        "stock_quantity": 1,
    }
    client.post("/medications", json=body, headers=headers)

    data = client.get(LOW_STOCK_URL, headers=headers).json()["data"]

    names = []
    for item in data["medications"]:
        names.append(item["medication_name"])

    assert names == ["Fast Med", "Slow Med", "No Schedule Med"]
    assert data["medications"][0]["days_left"] == 2
    assert data["medications"][1]["days_left"] == 4
    assert data["medications"][2]["days_left"] is None