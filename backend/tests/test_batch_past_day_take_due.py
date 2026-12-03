from datetime import timedelta

from app.utils.timezone_util import get_today_for_timezone

REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"
DOSES_URL = "/doses"
TAKE_DUE_URL = "/doses/take-due"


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


def day_text(days_from_today):
    day = get_today_for_timezone("Asia/Karachi") + timedelta(days=days_from_today)
    return day.isoformat()


def add_med(client, headers, name, time_text, stock=10):
    body = {
        "name": name,
        "dosage": "100 mg",
        "medication_type": "pill",
        "stock_quantity": stock,
        # Started 10 days ago, so past days have doses too
        "start_date": day_text(-10),
        "schedule": {
            "schedule_type": "daily",
            "times": [{"time_of_day": time_text, "dose_amount": 1}],
        },
    }
    response = client.post("/medications/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def get_stock(client, headers, medication_id):
    response = client.get("/medications/" + str(medication_id), headers=headers)
    return response.json()["data"]["stock_quantity"]


# ---------------- Past day ----------------


def test_yesterday_doses_are_created_as_missed(client):
    headers = get_auth_headers(client)
    add_med(client, headers, "Past Med", "09:00")

    response = client.get(DOSES_URL, params={"date": day_text(-1)}, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["day"] == day_text(-1)
    assert data["total"] == 1
    assert data["missed"] == 1
    assert data["doses"][0]["status"] == "missed"


def test_a_missed_dose_of_yesterday_can_be_taken(client):
    headers = get_auth_headers(client)
    medication_id = add_med(client, headers, "Past Med", "09:00")
    data = client.get(DOSES_URL, params={"date": day_text(-1)}, headers=headers).json()
    dose_id = data["data"]["doses"][0]["id"]

    response = client.put(DOSES_URL + "/" + str(dose_id) + "/take", headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "taken"
    assert get_stock(client, headers, medication_id) == 9


def test_opening_a_day_twice_does_not_make_new_doses(client):
    headers = get_auth_headers(client)
    add_med(client, headers, "Past Med", "09:00")
    params = {"date": day_text(-2)}

    client.get(DOSES_URL, params=params, headers=headers)
    data = client.get(DOSES_URL, params=params, headers=headers).json()["data"]

    assert data["total"] == 1


def test_today_by_date_is_pending(client):
    headers = get_auth_headers(client)
    add_med(client, headers, "Today Med", "23:59")

    data = client.get(DOSES_URL, params={"date": day_text(0)}, headers=headers).json()

    assert data["data"]["doses"][0]["status"] == "pending"


def test_future_date_fails(client):
    headers = get_auth_headers(client)
    response = client.get(DOSES_URL, params={"date": day_text(1)}, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "Date cannot be in the future"


def test_too_old_date_fails(client):
    headers = get_auth_headers(client)
    response = client.get(DOSES_URL, params={"date": day_text(-8)}, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "You can only open the last 7 days"


# ---------------- Take all due ----------------


def test_take_due_takes_only_doses_whose_time_has_come(client):
    headers = get_auth_headers(client)
    early_id = add_med(client, headers, "Early Med", "00:00")
    late_id = add_med(client, headers, "Late Med", "23:59")

    response = client.post(TAKE_DUE_URL, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert response.json()["message"] == "Due doses marked as taken"
    assert data["taken"] == 1
    assert data["doses"][0]["medication_name"] == "Early Med"
    assert get_stock(client, headers, early_id) == 9
    assert get_stock(client, headers, late_id) == 10


def test_take_due_with_nothing_due(client):
    headers = get_auth_headers(client)
    add_med(client, headers, "Late Med", "23:59")

    response = client.post(TAKE_DUE_URL, headers=headers)

    assert response.status_code == 200
    assert response.json()["message"] == "No doses are due right now"
    assert response.json()["data"]["taken"] == 0


def test_take_due_twice_does_not_take_again(client):
    headers = get_auth_headers(client)
    medication_id = add_med(client, headers, "Early Med", "00:00")

    client.post(TAKE_DUE_URL, headers=headers)
    response = client.post(TAKE_DUE_URL, headers=headers)

    assert response.json()["data"]["taken"] == 0
    assert get_stock(client, headers, medication_id) == 9