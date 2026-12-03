from app.utils.timezone_util import get_today_for_timezone

MEDICATIONS_URL = "/medications"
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


def add_with_schedule(client, headers, schedule, stock):
    body = {
        "name": "List Med",
        "dosage": "100 mg",
        "medication_type": "pill",
        "stock_quantity": stock,
        "schedule": schedule,
    }
    response = client.post(MEDICATIONS_URL + "/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def get_items(client, headers, params=None):
    response = client.get(MEDICATIONS_URL, params=params, headers=headers)
    return response.json()["data"]


def test_daily_medicine_has_summary_next_dose_and_days_left(client):
    headers = get_auth_headers(client)
    schedule = {
        "schedule_type": "daily",
        "times": [
            {"time_of_day": "08:00", "dose_amount": 1},
            {"time_of_day": "20:00", "dose_amount": 1},
        ],
    }
    add_with_schedule(client, headers, schedule, 10)

    item = get_items(client, headers)[0]

    assert item["schedule_summary"]["schedule_type"] == "daily"
    assert item["schedule_summary"]["times"] == ["08:00", "20:00"]
    assert item["next_dose_at"] is not None
    assert item["days_left"] == 5


def test_weekly_medicine_days_left(client):
    headers = get_auth_headers(client)
    schedule = {
        "schedule_type": "weekly",
        "days_of_week": [0],
        "times": [{"time_of_day": "09:00", "dose_amount": 1}],
    }
    add_with_schedule(client, headers, schedule, 7)

    item = get_items(client, headers)[0]

    assert item["schedule_summary"]["days_of_week"] == [0]
    assert item["days_left"] == 49


def test_medicine_without_schedule_has_no_extras(client):
    headers = get_auth_headers(client)
    body = {
        "name": "Plain Med",
        "dosage": "1 unit",
        "medication_type": "pill",
        "start_date": "2026-11-01",
    }
    client.post(MEDICATIONS_URL, json=body, headers=headers)

    item = get_items(client, headers)[0]

    assert item["schedule_summary"] is None
    assert item["next_dose_at"] is None
    assert item["days_left"] is None
    assert item["stopped_at"] is None


def test_stopped_at_is_set_on_delete_and_cleared_on_restore(client):
    headers = get_auth_headers(client)
    schedule = {
        "schedule_type": "daily",
        "times": [{"time_of_day": "08:00", "dose_amount": 1}],
    }
    medication_id = add_with_schedule(client, headers, schedule, 10)

    client.delete(MEDICATIONS_URL + "/" + str(medication_id), headers=headers)
    stopped = get_items(client, headers, {"is_active": False})[0]
    today_text = get_today_for_timezone("Asia/Karachi").isoformat()
    assert stopped["stopped_at"] == today_text

    restore_body = {
        "name": "List Med",
        "dosage": "100 mg",
        "medication_type": "pill",
        "start_date": "2026-11-01",
        "is_active": True,
    }
    client.put(MEDICATIONS_URL + "/" + str(medication_id), json=restore_body, headers=headers)
    restored = get_items(client, headers)[0]
    assert restored["stopped_at"] is None