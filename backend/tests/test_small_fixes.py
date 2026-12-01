from datetime import datetime, timezone

from app.database.connection import get_db
from app.main import app
from app.repositories import dose_repository

MEDICATIONS_URL = "/medications"
TODAY_URL = "/doses/today"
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
    login_data = {"email": "test@example.com", "password": "test12345"}
    response = client.post(LOGIN_URL, json=login_data)
    token = response.json()["data"]["access_token"]
    return {"Authorization": "Bearer " + token}


def add_med_with_schedule(client, headers, times, stock_quantity=0, extra=None):
    body = {
        "name": "Fix Test Med",
        "dosage": "500 mg",
        "medication_type": "pill",
        "stock_quantity": stock_quantity,
        "schedule": {"schedule_type": "daily", "times": times},
    }
    if extra is not None:
        for key in extra:
            body[key] = extra[key]
    response = client.post(MEDICATIONS_URL + "/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def get_today(client, headers):
    response = client.get(TODAY_URL, headers=headers)
    return response.json()["data"]


def schedule_url(medication_id):
    return MEDICATIONS_URL + "/" + str(medication_id) + "/schedule"


def test_claim_dose_works_only_once(client):
    headers = get_auth_headers(client)
    add_med_with_schedule(client, headers, [{"time_of_day": "23:59", "dose_amount": 1}])
    dose_id = get_today(client, headers)["doses"][0]["id"]

    db_generator = app.dependency_overrides[get_db]()
    db = next(db_generator)
    first = dose_repository.claim_dose(db, dose_id, "taken", datetime.now(timezone.utc))
    second = dose_repository.claim_dose(db, dose_id, "taken", datetime.now(timezone.utc))
    db.commit()
    db_generator.close()

    assert first == 1
    assert second == 0


def test_take_then_skip_keeps_stock_and_status(client):
    headers = get_auth_headers(client)
    medication_id = add_med_with_schedule(
        client,
        headers,
        [{"time_of_day": "23:59", "dose_amount": 2}],
        stock_quantity=10,
    )
    dose_id = str(get_today(client, headers)["doses"][0]["id"])

    take = client.put("/doses/" + dose_id + "/take", headers=headers)
    skip = client.put("/doses/" + dose_id + "/skip", headers=headers)
    medication = client.get(MEDICATIONS_URL + "/" + str(medication_id), headers=headers)

    assert take.status_code == 200
    assert take.json()["data"]["status"] == "taken"
    assert skip.status_code == 400
    assert skip.json()["message"] == "This dose is already marked as taken"
    assert medication.json()["data"]["stock_quantity"] == 8


def test_editing_schedule_keeps_past_doses_and_removes_future_ones(client):
    headers = get_auth_headers(client)
    medication_id = add_med_with_schedule(
        client,
        headers,
        [
            {"time_of_day": "00:00", "dose_amount": 1},
            {"time_of_day": "23:59", "dose_amount": 1},
        ],
    )
    assert get_today(client, headers)["total"] == 2

    new_body = {
        "schedule_type": "daily",
        "times": [{"time_of_day": "23:59", "dose_amount": 1}],
    }
    response = client.put(schedule_url(medication_id), json=new_body, headers=headers)
    today = get_today(client, headers)

    assert response.status_code == 200
    # The dose of 00:00 already passed, so it stays. The new 23:59 dose is created again.
    assert today["total"] == 2
    assert today["doses"][0]["time_of_day"] is None
    assert today["doses"][1]["time_of_day"] == "23:59:00"


def test_deleting_schedule_keeps_past_doses(client):
    headers = get_auth_headers(client)
    medication_id = add_med_with_schedule(
        client,
        headers,
        [
            {"time_of_day": "00:00", "dose_amount": 1},
            {"time_of_day": "23:59", "dose_amount": 1},
        ],
    )
    assert get_today(client, headers)["total"] == 2

    response = client.delete(schedule_url(medication_id), headers=headers)
    today = get_today(client, headers)

    assert response.status_code == 200
    assert today["total"] == 1
    assert today["doses"][0]["status"] == "pending"


def test_today_doses_include_type_icon_and_food(client):
    headers = get_auth_headers(client)
    add_med_with_schedule(
        client,
        headers,
        [{"time_of_day": "23:59", "dose_amount": 1}],
        extra={"icon": "pill_blue", "food_instruction": "after_meal"},
    )

    dose = get_today(client, headers)["doses"][0]

    assert dose["medication_type"] == "pill"
    assert dose["icon"] == "pill_blue"
    assert dose["food_instruction"] == "after_meal"