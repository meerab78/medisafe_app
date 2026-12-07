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


def add_as_needed(client, headers, stock=10):
    body = {
        "name": "Painkiller",
        "dosage": "500 mg",
        "medication_type": "pill",
        "stock_quantity": stock,
        "schedule": {"schedule_type": "as_needed"},
    }
    return client.post("/medications/with-schedule", json=body, headers=headers)


def add_daily(client, headers):
    body = {
        "name": "Daily Med",
        "dosage": "100 mg",
        "medication_type": "pill",
        "stock_quantity": 10,
        "schedule": {
            "schedule_type": "daily",
            "times": [{"time_of_day": "23:59", "dose_amount": 1}],
        },
    }
    response = client.post("/medications/with-schedule", json=body, headers=headers)
    return response.json()["data"]["medication"]["id"]


def take_now_url(medication_id):
    return "/medications/" + str(medication_id) + "/take-now"


def get_stock(client, headers, medication_id):
    response = client.get("/medications/" + str(medication_id), headers=headers)
    return response.json()["data"]["stock_quantity"]


def test_as_needed_medicine_has_no_times(client):
    headers = get_auth_headers(client)
    response = add_as_needed(client, headers)
    data = response.json()["data"]

    assert response.status_code == 201
    assert data["schedule"]["schedule_type"] == "as_needed"
    assert data["schedule"]["times"] == []


def test_as_needed_with_times_fails(client):
    headers = get_auth_headers(client)
    body = {
        "name": "Painkiller",
        "dosage": "500 mg",
        "medication_type": "pill",
        "schedule": {
            "schedule_type": "as_needed",
            "times": [{"time_of_day": "08:00", "dose_amount": 1}],
        },
    }
    response = client.post("/medications/with-schedule", json=body, headers=headers)

    assert response.status_code == 422


def test_no_planned_doses_today(client):
    headers = get_auth_headers(client)
    add_as_needed(client, headers)

    data = client.get("/doses/today", headers=headers).json()["data"]

    assert data["total"] == 0


def test_take_now_saves_a_taken_dose_and_counts_today(client):
    headers = get_auth_headers(client)
    medication_id = add_as_needed(client, headers).json()["data"]["medication"]["id"]

    first = client.post(take_now_url(medication_id), headers=headers)
    second = client.post(take_now_url(medication_id), headers=headers)

    assert first.status_code == 201
    assert first.json()["data"]["dose"]["status"] == "taken"
    assert first.json()["data"]["taken_today"] == 1
    assert second.json()["data"]["taken_today"] == 2
    assert get_stock(client, headers, medication_id) == 8

    today = client.get("/doses/today", headers=headers).json()["data"]
    assert today["taken"] == 2


def test_take_now_on_a_daily_medicine_fails(client):
    headers = get_auth_headers(client)
    medication_id = add_daily(client, headers)

    response = client.post(take_now_url(medication_id), headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "Only as-needed medicines can be taken this way"


def test_undo_removes_an_as_needed_dose(client):
    headers = get_auth_headers(client)
    medication_id = add_as_needed(client, headers).json()["data"]["medication"]["id"]
    taken = client.post(take_now_url(medication_id), headers=headers)
    dose_id = taken.json()["data"]["dose"]["id"]

    response = client.put("/doses/" + str(dose_id) + "/undo", headers=headers)

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "removed"
    assert get_stock(client, headers, medication_id) == 10
    today = client.get("/doses/today", headers=headers).json()["data"]
    assert today["total"] == 0


def test_as_needed_does_not_count_in_adherence(client):
    headers = get_auth_headers(client)
    medication_id = add_as_needed(client, headers).json()["data"]["medication"]["id"]
    client.post(take_now_url(medication_id), headers=headers)

    report = client.get(
        "/reports/adherence", params={"period": "day"}, headers=headers
    ).json()["data"]

    assert report["taken"] == 0
    assert report["by_medication"] == []


def test_medicine_list_for_as_needed(client):
    headers = get_auth_headers(client)
    add_as_needed(client, headers)

    item = client.get("/medications", headers=headers).json()["data"][0]

    assert item["schedule_summary"]["schedule_type"] == "as_needed"
    assert item["schedule_summary"]["times"] == []
    assert item["next_dose_at"] is None
    assert item["days_left"] is None


def test_wizard_has_the_as_needed_option(client):
    data = client.get("/options/medication-wizard").json()["data"]

    steps = {}
    for step in data["steps"]:
        steps[step["id"]] = step

    values = []
    for option in steps["frequency"]["options"]:
        values.append(option["value"])

    assert data["version"] == 2
    assert "as_needed" in values
    assert steps["times_per_day"]["show_when"]["not_equals"] == "as_needed"