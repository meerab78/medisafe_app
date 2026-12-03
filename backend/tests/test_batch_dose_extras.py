from datetime import datetime, timedelta, timezone

from app.database.connection import get_db
from app.main import app
from app.models.dose_log_model import DoseLog
from app.utils.timezone_util import get_today_for_timezone

MEDICATIONS_URL = "/medications"
TODAY_URL = "/doses/today"
REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"


def get_headers_for(client, email):
    user_data = {
        "full_name": "Test User",
        "email": email,
        "password": "test12345",
        "timezone": "Asia/Karachi",
    }
    client.post(REGISTER_URL, json=user_data)
    response = client.post(LOGIN_URL, json={"email": email, "password": "test12345"})
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def get_auth_headers(client):
    return get_headers_for(client, "test@example.com")


def add_med(client, headers, stock=10, dose_amount=2):
    body = {
        "name": "Undo Med",
        "dosage": "100 mg",
        "medication_type": "pill",
        "stock_quantity": stock,
        "schedule": {
            "schedule_type": "daily",
            "times": [{"time_of_day": "23:59", "dose_amount": dose_amount}],
        },
    }
    response = client.post(MEDICATIONS_URL + "/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def get_first_dose_id(client, headers):
    response = client.get(TODAY_URL, headers=headers)
    return response.json()["data"]["doses"][0]["id"]


def get_stock(client, headers, medication_id):
    response = client.get(MEDICATIONS_URL + "/" + str(medication_id), headers=headers)
    return response.json()["data"]["stock_quantity"]


def dose_url(dose_id, action):
    return "/doses/" + str(dose_id) + "/" + action


def insert_old_taken_dose(medication_id, days_ago):
    old_day = get_today_for_timezone("Asia/Karachi") - timedelta(days=days_ago)
    old_time = datetime.now(timezone.utc) - timedelta(days=days_ago)

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    dose = DoseLog(
        medication_id=medication_id,
        schedule_time_id=None,
        scheduled_date=old_day,
        scheduled_at=old_time,
        status="taken",
        taken_at=old_time,
    )
    db.add(dose)
    db.commit()
    db.refresh(dose)
    dose_id = dose.id
    db_generator.close()
    return dose_id


def test_undo_taken_dose_gives_the_stock_back(client):
    headers = get_auth_headers(client)
    medication_id = add_med(client, headers)
    dose_id = get_first_dose_id(client, headers)

    client.put(dose_url(dose_id, "take"), headers=headers)
    assert get_stock(client, headers, medication_id) == 8

    response = client.put(dose_url(dose_id, "undo"), headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert response.json()["message"] == "Dose set back to pending"
    assert data["status"] == "pending"
    assert data["taken_at"] is None
    assert get_stock(client, headers, medication_id) == 10


def test_undo_skipped_dose_keeps_the_stock(client):
    headers = get_auth_headers(client)
    medication_id = add_med(client, headers)
    dose_id = get_first_dose_id(client, headers)

    client.put(dose_url(dose_id, "skip"), headers=headers)
    response = client.put(dose_url(dose_id, "undo"), headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "pending"
    assert get_stock(client, headers, medication_id) == 10


def test_undo_pending_dose_fails(client):
    headers = get_auth_headers(client)
    add_med(client, headers)
    dose_id = get_first_dose_id(client, headers)

    response = client.put(dose_url(dose_id, "undo"), headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "Only a taken or skipped dose can be undone"


def test_other_user_cannot_undo(client):
    my_headers = get_auth_headers(client)
    add_med(client, my_headers)
    dose_id = get_first_dose_id(client, my_headers)
    client.put(dose_url(dose_id, "take"), headers=my_headers)

    other_headers = get_headers_for(client, "other@example.com")
    response = client.put(dose_url(dose_id, "undo"), headers=other_headers)

    assert response.status_code == 404
    assert response.json()["message"] == "Dose not found"


def test_old_dose_cannot_be_undone(client):
    headers = get_auth_headers(client)
    medication_id = add_med(client, headers)
    old_dose_id = insert_old_taken_dose(medication_id, 5)

    response = client.put(dose_url(old_dose_id, "undo"), headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "This dose is too old to undo"


def test_taken_at_can_be_in_the_past(client):
    headers = get_auth_headers(client)
    add_med(client, headers)
    dose_id = get_first_dose_id(client, headers)
    yesterday = get_today_for_timezone("Asia/Karachi") - timedelta(days=1)

    body = {"taken_at": yesterday.isoformat() + "T08:00:00"}
    response = client.put(dose_url(dose_id, "take"), json=body, headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "taken"
    assert response.json()["data"]["taken_at"] is not None


def test_taken_at_in_the_future_fails(client):
    headers = get_auth_headers(client)
    add_med(client, headers)
    dose_id = get_first_dose_id(client, headers)
    tomorrow = get_today_for_timezone("Asia/Karachi") + timedelta(days=1)

    body = {"taken_at": tomorrow.isoformat() + "T08:00:00"}
    response = client.put(dose_url(dose_id, "take"), json=body, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "Taken time cannot be in the future"