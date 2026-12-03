MEASUREMENTS_URL = "/measurements"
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


def add(client, headers, body):
    return client.post(MEASUREMENTS_URL, json=body, headers=headers)


def test_add_blood_pressure(client):
    headers = get_auth_headers(client)
    body = {"measurement_type": "blood_pressure", "value_1": 120, "value_2": 80}
    response = add(client, headers, body)
    data = response.json()["data"]

    assert response.status_code == 201
    assert data["unit"] == "mmHg"
    assert data["display"] == "120/80 mmHg"
    assert data["measured_at"] is not None


def test_add_weight_and_glucose(client):
    headers = get_auth_headers(client)
    weight = add(client, headers, {"measurement_type": "weight", "value_1": 72.5})
    glucose_body = {"measurement_type": "blood_glucose", "value_1": 5.6, "unit": "mmol/L"}
    glucose = add(client, headers, glucose_body)

    assert weight.json()["data"]["display"] == "72.5 kg"
    assert glucose.json()["data"]["display"] == "5.6 mmol/L"


def test_blood_pressure_needs_both_numbers(client):
    headers = get_auth_headers(client)
    response = add(client, headers, {"measurement_type": "blood_pressure", "value_1": 120})

    assert response.status_code == 400
    assert response.json()["message"] == "Blood pressure needs both numbers"


def test_wrong_unit_fails(client):
    headers = get_auth_headers(client)
    body = {"measurement_type": "weight", "value_1": 70, "unit": "mmHg"}
    response = add(client, headers, body)

    assert response.status_code == 400
    assert response.json()["message"] == "Unit must be one of: kg, lb"


def test_too_high_value_fails(client):
    headers = get_auth_headers(client)
    response = add(client, headers, {"measurement_type": "blood_glucose", "value_1": 1200})

    assert response.status_code == 400
    assert response.json()["message"] == "Value must be between 20 and 1000 mg/dL"


def test_future_time_fails(client):
    headers = get_auth_headers(client)
    body = {"measurement_type": "weight", "value_1": 70, "measured_at": "2099-01-01T08:00:00"}
    response = add(client, headers, body)

    assert response.status_code == 400
    assert response.json()["message"] == "Measured time cannot be in the future"


def test_unknown_type_fails(client):
    headers = get_auth_headers(client)
    response = add(client, headers, {"measurement_type": "temperature", "value_1": 37})

    assert response.status_code == 422


def test_list_filter_by_type(client):
    headers = get_auth_headers(client)
    add(client, headers, {"measurement_type": "weight", "value_1": 70})
    add(client, headers, {"measurement_type": "blood_glucose", "value_1": 110})

    response = client.get(MEASUREMENTS_URL, params={"type": "weight"}, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert len(data) == 1
    assert data[0]["measurement_type"] == "weight"


def test_list_by_dates(client):
    headers = get_auth_headers(client)
    add(client, headers, {
        "measurement_type": "weight", "value_1": 70, "measured_at": "2026-11-10T09:00:00"
    })
    add(client, headers, {
        "measurement_type": "weight", "value_1": 71, "measured_at": "2026-11-20T09:00:00"
    })

    params = {"from": "2026-11-15", "to": "2026-11-25"}
    data = client.get(MEASUREMENTS_URL, params=params, headers=headers).json()["data"]

    assert len(data) == 1
    assert data[0]["value_1"] == 71


def test_latest_has_one_of_each_type(client):
    headers = get_auth_headers(client)
    add(client, headers, {
        "measurement_type": "weight", "value_1": 70, "measured_at": "2026-11-10T09:00:00"
    })
    add(client, headers, {
        "measurement_type": "weight", "value_1": 71, "measured_at": "2026-11-20T09:00:00"
    })

    data = client.get(MEASUREMENTS_URL + "/latest", headers=headers).json()["data"]

    assert data["weight"]["value_1"] == 71
    assert data["blood_pressure"] is None
    assert data["blood_glucose"] is None


def test_update_and_delete(client):
    headers = get_auth_headers(client)
    created = add(client, headers, {"measurement_type": "weight", "value_1": 70})
    measurement_url = MEASUREMENTS_URL + "/" + str(created.json()["data"]["id"])

    updated = client.put(
        measurement_url, json={"measurement_type": "weight", "value_1": 69}, headers=headers
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["display"] == "69 kg"

    deleted = client.delete(measurement_url, headers=headers)
    assert deleted.status_code == 200
    assert client.get(measurement_url, headers=headers).status_code == 404


def test_other_user_cannot_see_my_measurement(client):
    my_headers = get_auth_headers(client)
    created = add(client, my_headers, {"measurement_type": "weight", "value_1": 70})
    measurement_url = MEASUREMENTS_URL + "/" + str(created.json()["data"]["id"])

    other_headers = get_headers_for(client, "other@example.com")
    response = client.get(measurement_url, headers=other_headers)

    assert response.status_code == 404
    assert response.json()["message"] == "Measurement not found"