MEDICATIONS_URL = "/medications"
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
    login_data = {"email": email, "password": "test12345"}
    response = client.post(LOGIN_URL, json=login_data)
    token = response.json()["data"]["access_token"]
    return {"Authorization": "Bearer " + token}


def get_auth_headers(client):
    return get_headers_for(client, "test@example.com")


def make_update_body():
    # Returns a fresh dictionary each time
    body = {
        "name": "Updated Med",
        "dosage": "250 mg",
        "medication_type": "pill",
        "schedule": {
            "schedule_type": "weekly",
            "days_of_week": [3, 1],
            "times": [{"time_of_day": "09:00", "dose_amount": 1}],
        },
    }
    return body


def create_medication(client, headers):
    body = {
        "name": "Original Med",
        "dosage": "500 mg",
        "medication_type": "pill",
        "start_date": "2026-11-01",
        "schedule": {
            "schedule_type": "daily",
            "times": [
                {"time_of_day": "08:00", "dose_amount": 1},
                {"time_of_day": "20:00", "dose_amount": 1},
            ],
        },
    }
    response = client.post(MEDICATIONS_URL + "/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def update_url(medication_id):
    return MEDICATIONS_URL + "/" + str(medication_id) + "/with-schedule"


def test_update_changes_medication_and_schedule(client):
    headers = get_auth_headers(client)
    medication_id = create_medication(client, headers)

    response = client.put(
        update_url(medication_id), json=make_update_body(), headers=headers
    )
    body = response.json()

    assert response.status_code == 200
    assert body["success"] is True
    assert body["message"] == "Medication and schedule updated successfully"
    assert body["data"]["medication"]["name"] == "Updated Med"
    assert body["data"]["medication"]["dosage"] == "250 mg"
    assert body["data"]["schedule"]["schedule_type"] == "weekly"
    assert body["data"]["schedule"]["days_of_week"] == [1, 3]
    assert len(body["data"]["schedule"]["times"]) == 1

    # The normal endpoints show the same data
    schedule_url = MEDICATIONS_URL + "/" + str(medication_id) + "/schedule"
    schedule = client.get(schedule_url, headers=headers)
    assert schedule.json()["data"]["schedule_type"] == "weekly"


def test_old_start_date_is_kept_when_missing(client):
    headers = get_auth_headers(client)
    medication_id = create_medication(client, headers)

    response = client.put(
        update_url(medication_id), json=make_update_body(), headers=headers
    )

    assert response.json()["data"]["medication"]["start_date"] == "2026-11-01"


def test_other_user_cannot_update(client):
    my_headers = get_auth_headers(client)
    medication_id = create_medication(client, my_headers)

    other_headers = get_headers_for(client, "other@example.com")
    response = client.put(
        update_url(medication_id), json=make_update_body(), headers=other_headers
    )

    assert response.status_code == 404
    assert response.json()["message"] == "Medication not found"


def test_invalid_schedule_changes_nothing(client):
    headers = get_auth_headers(client)
    medication_id = create_medication(client, headers)

    body = make_update_body()
    # Weekly schedule without days is not valid
    body["schedule"] = {
        "schedule_type": "weekly",
        "times": [{"time_of_day": "09:00", "dose_amount": 1}],
    }
    response = client.put(update_url(medication_id), json=body, headers=headers)
    assert response.status_code == 422

    medication = client.get(MEDICATIONS_URL + "/" + str(medication_id), headers=headers)
    assert medication.json()["data"]["name"] == "Original Med"


def test_update_creates_a_schedule_when_there_is_none(client):
    headers = get_auth_headers(client)
    plain_body = {
        "name": "Plain Med",
        "dosage": "1 unit",
        "medication_type": "pill",
        "start_date": "2026-11-01",
    }
    created = client.post(MEDICATIONS_URL, json=plain_body, headers=headers)
    medication_id = created.json()["data"]["id"]

    response = client.put(
        update_url(medication_id), json=make_update_body(), headers=headers
    )

    assert response.status_code == 200
    schedule_url = MEDICATIONS_URL + "/" + str(medication_id) + "/schedule"
    assert client.get(schedule_url, headers=headers).status_code == 200


def test_end_date_before_the_old_start_date_fails(client):
    headers = get_auth_headers(client)
    medication_id = create_medication(client, headers)

    body = make_update_body()
    body["end_date"] = "2026-10-01"
    response = client.put(update_url(medication_id), json=body, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "End date cannot be before start date"


def test_is_active_false_hides_the_medication(client):
    headers = get_auth_headers(client)
    medication_id = create_medication(client, headers)

    body = make_update_body()
    body["is_active"] = False
    response = client.put(update_url(medication_id), json=body, headers=headers)
    listing = client.get(MEDICATIONS_URL, headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["medication"]["is_active"] is False
    assert len(listing.json()["data"]) == 0


def test_update_with_schedule_requires_a_token(client):
    response = client.put(update_url(1), json=make_update_body())

    # Depending on the FastAPI version this is 401 or 403
    assert response.status_code in (401, 403)