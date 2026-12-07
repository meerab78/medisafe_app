REGISTER_URL = "/auth/register"
LOGIN_URL = "/auth/login"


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


def get_my_id(client, headers):
    return client.get("/users/me", headers=headers).json()["data"]["id"]


def connect_caregiver(client, patient_headers, caregiver_headers, can_view_health):
    body = {"can_view_health": can_view_health}
    code = client.post("/caregivers/invite-code", json=body, headers=patient_headers)
    code_text = code.json()["data"]["code"]
    client.post("/caregivers/join", json={"code": code_text}, headers=caregiver_headers)


def add_weight(client, headers, value):
    body = {"measurement_type": "weight", "value_1": value}
    return client.post("/measurements", json=body, headers=headers)


def add_medicine(client, headers):
    body = {
        "name": "Patch Med",
        "dosage": "100 mg",
        "medication_type": "pill",
        "start_date": "2026-11-01",
        "stock_quantity": 10,
    }
    response = client.post("/medications", json=body, headers=headers)
    return response.json()["data"]["id"]


# ---------------- Caregiver health view ----------------


def test_caregiver_with_health_permission_sees_measurements(client):
    patient_headers = get_headers_for(client, "test@example.com", "Ayesha")
    caregiver_headers = get_headers_for(client, "caregiver@example.com", "Care Giver")
    connect_caregiver(client, patient_headers, caregiver_headers, True)
    add_weight(client, patient_headers, 70)
    patient_id = get_my_id(client, patient_headers)

    url = "/caregivers/patients/" + str(patient_id) + "/measurements"
    response = client.get(url, headers=caregiver_headers)
    latest = client.get(url + "/latest", headers=caregiver_headers).json()["data"]

    assert response.status_code == 200
    assert len(response.json()["data"]) == 1
    assert latest["weight"]["display"] == "70 kg"


def test_caregiver_without_health_permission_gets_404(client):
    patient_headers = get_headers_for(client, "test@example.com", "Ayesha")
    caregiver_headers = get_headers_for(client, "caregiver@example.com", "Care Giver")
    connect_caregiver(client, patient_headers, caregiver_headers, False)
    patient_id = get_my_id(client, patient_headers)

    url = "/caregivers/patients/" + str(patient_id) + "/measurements"
    response = client.get(url, headers=caregiver_headers)

    assert response.status_code == 404
    assert response.json()["message"] == "Patient not found"


def test_stranger_cannot_see_measurements(client):
    patient_headers = get_headers_for(client, "test@example.com", "Ayesha")
    stranger_headers = get_headers_for(client, "stranger@example.com", "Stranger")
    add_weight(client, patient_headers, 70)
    patient_id = get_my_id(client, patient_headers)

    url = "/caregivers/patients/" + str(patient_id) + "/measurements/latest"
    response = client.get(url, headers=stranger_headers)

    assert response.status_code == 404


# ---------------- Wizard ETag ----------------


def test_wizard_sends_an_etag(client):
    response = client.get("/options/medication-wizard")

    assert response.status_code == 200
    assert response.headers["etag"].startswith('"')


def test_same_etag_gives_304(client):
    first = client.get("/options/medication-wizard")
    etag = first.headers["etag"]

    second = client.get("/options/medication-wizard", headers={"If-None-Match": etag})

    assert second.status_code == 304
    assert second.content == b""


def test_old_etag_gives_the_full_wizard(client):
    response = client.get(
        "/options/appointment-wizard", headers={"If-None-Match": '"old-version"'}
    )

    assert response.status_code == 200
    assert response.json()["success"] is True


# ---------------- Export ----------------


def test_export_has_my_data(client):
    headers = get_headers_for(client, "test@example.com", "Ayesha")
    add_medicine(client, headers)
    add_weight(client, headers, 70)

    response = client.get("/users/me/export", headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["profile"]["email"] == "test@example.com"
    assert data["medications"][0]["name"] == "Patch Med"
    assert data["health_measurements"][0]["value_1"] == 70


def test_export_has_no_secrets(client):
    headers = get_headers_for(client, "test@example.com")
    response = client.get("/users/me/export", headers=headers)

    assert "hashed_password" not in response.text
    assert "token_version" not in response.text


# ---------------- Partial medicine update ----------------


def test_patch_changes_only_the_sent_field(client):
    headers = get_headers_for(client, "test@example.com")
    medication_id = add_medicine(client, headers)

    url = "/medications/" + str(medication_id)
    response = client.patch(url, json={"dosage": "250 mg"}, headers=headers)
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["dosage"] == "250 mg"
    assert data["name"] == "Patch Med"
    assert data["stock_quantity"] == 10


def test_patch_checks_the_rules(client):
    headers = get_headers_for(client, "test@example.com")
    medication_id = add_medicine(client, headers)

    url = "/medications/" + str(medication_id)
    response = client.patch(url, json={"end_date": "2026-10-01"}, headers=headers)

    assert response.status_code == 400
    assert response.json()["message"] == "End date cannot be before start date"


def test_patch_can_stop_a_medicine(client):
    headers = get_headers_for(client, "test@example.com")
    medication_id = add_medicine(client, headers)

    url = "/medications/" + str(medication_id)
    response = client.patch(url, json={"is_active": False}, headers=headers)
    data = response.json()["data"]

    assert data["is_active"] is False
    assert data["stopped_at"] is not None


def test_patch_other_users_medicine_gives_404(client):
    my_headers = get_headers_for(client, "test@example.com")
    medication_id = add_medicine(client, my_headers)
    other_headers = get_headers_for(client, "other@example.com")

    url = "/medications/" + str(medication_id)
    response = client.patch(url, json={"dosage": "1 mg"}, headers=other_headers)

    assert response.status_code == 404